#!/usr/bin/env python3
"""
Lemmings Squad — Deterministic Antigravity `run_workflow` Orchestrator (lemmings_workflow.py)

Eliminates Commander LLM turn latency for mechanical DAG state transitions by
running the entire post-approval lifecycle in Python via Antigravity's `run_workflow`
primitives (`phase`, `agent`, `parallel`, `log`, `tokens_used`, `args`, `WORKSPACES`):

  1. DAG Ready-Queue Scheduling (`state_manager.py next-ready-tasks`) — no Wave Barrier stalls.
  2. Model Tiering ("Fast on first try, Heavy on retry"): `flash` for first-attempt Builders,
     automatic escalation to `pro` on retry/high-complexity, `pro` for Inspector & Bomber.
  3. Compact JSON outputs via agent `schema` (no verbose intermediate 04/05 Markdown files).
  4. Fused Final Gate (`Inspector + Bomber` merged when auditing the last remaining batch).
  5. Deterministic Floater Short-Circuit (`state_manager.py evaluate-deploy`) — zero LLM calls
     when deploy is disabled or `deploy_target == "none"`.

Expected `Args` JSON:
  {
    "workspace": "/abs/path/to/repo",     # optional; defaults to WORKSPACES[0]
    "run_id": "20261228-my-feature",      # required
    "max_concurrency": 6,                 # optional; default 6
    "max_loop_iterations": 25             # optional; safety cap
  }
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

SCRIPTS_DIR = Path(__file__).resolve().parent
STATE_MANAGER = SCRIPTS_DIR / "state_manager.py"
VERIFY_WAVE = SCRIPTS_DIR / "verify_wave.py"
BOMBER_CHECKS = SCRIPTS_DIR / "run_bomber_checks.py"

BUILDER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["task_id", "status", "summary", "verification_exit_code"],
    "properties": {
        "task_id": {"type": "string"},
        "status": {"type": "string", "enum": ["DEV_DONE", "BLOCKED"]},
        "summary": {"type": "string"},
        "files_touched": {"type": "array", "items": {"type": "string"}},
        "verification_exit_code": {"type": "integer"},
    },
}

INSPECTOR_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["verdicts", "summary"],
    "properties": {
        "summary": {"type": "string"},
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["task_id", "status", "feedback"],
                "properties": {
                    "task_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["VERIFIED", "FAILED_VALIDATION"]},
                    "feedback": {"type": "string"},
                },
            },
        },
    },
}

BOMBER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["verdict", "summary"],
    "properties": {
        "verdict": {"type": "string", "enum": ["PASSED", "FAILED"]},
        "summary": {"type": "string"},
        "hotfix_tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "id",
                    "title",
                    "description",
                    "target_files",
                    "acceptance_criteria",
                    "verification_cmd",
                ],
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "target_files": {"type": "array", "items": {"type": "string"}},
                    "test_files": {"type": "array", "items": {"type": "string"}},
                    "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                    "verification_cmd": {"type": "string"},
                },
            },
        },
    },
}

FLOATER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["verdict", "environment", "summary"],
    "properties": {
        "verdict": {"type": "string", "enum": ["DEPLOYED", "SKIPPED", "FAILED"]},
        "environment": {"type": "string"},
        "summary": {"type": "string"},
    },
}


def _run_py_json(script: Path, cli_args: List[str]) -> Dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(script), *cli_args],
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout.strip() or proc.stderr.strip()
    if proc.returncode != 0:
        raise RuntimeError(f"{script.name} failed (exit {proc.returncode}): {out}")
    return json.loads(out) if out else {"ok": True}


def _build_builder_prompt(workspace: Path, run_dir: Path, task: Dict[str, Any]) -> str:
    return (
        f"Implement task {task['id']} ({task['title']}) in workspace '{workspace}'.\n"
        f"Run directory: '{run_dir}'.\n"
        f"STRICT FILE OWNERSHIP: Only create or modify files in target_files={task.get('target_files')} "
        f"and test_files={task.get('test_files')}. Touching any other file fails automated git-diff audit.\n"
        f"Description: {task.get('description')}\n"
        f"Acceptance Criteria: {json.dumps(task.get('acceptance_criteria', []), ensure_ascii=False)}\n"
        f"Prior Inspector Feedback (if retry): {json.dumps(task.get('inspector_history', []), ensure_ascii=False)}\n"
        f"Verification Command (MUST pass exit 0): {task.get('verification_cmd')}\n"
        f"COMPACT MODE: Do NOT write a verbose 04-*.md report file. Instead, return your concise structured "
        f"JSON summary via finish() once verification_cmd exits 0."
    )


def _build_inspector_prompt(
    workspace: Path, run_dir: Path, tasks: List[Dict[str, Any]], preaudit: Dict[str, Any]
) -> str:
    task_ids = [t["id"] for t in tasks]
    return (
        f"Zero-Trust Audit for tasks {task_ids} in workspace '{workspace}' (run '{run_dir}').\n"
        f"You are READ-ONLY on application code — never modify target_files or test_files.\n"
        f"Deterministic Pre-Audit (`verify_wave.py`) already executed:\n"
        f"{json.dumps(preaudit, indent=2, ensure_ascii=False)}\n\n"
        f"Inspect the git diff, target_files, and test_files for wiring, edge cases, fake tests, and "
        f"acceptance criteria. If `ownership_violations` is non-empty or deterministic checks failed, "
        f"mark affected tasks FAILED_VALIDATION with exact file/line actionable feedback.\n"
        f"COMPACT MODE: Do NOT write a verbose 05-*.md report file; return structured verdicts via finish()."
    )


def _build_bomber_prompt(
    workspace: Path,
    run_dir: Path,
    bomber_data: Dict[str, Any],
    fused_tasks: List[Dict[str, Any]],
    fused_preaudit: Dict[str, Any] | None,
) -> str:
    fused_section = ""
    if fused_tasks:
        fused_section = (
            f"\nFUSED FINAL GATE MODE: You are also acting as Zero-Trust Inspector for the final "
            f"unverified batch {[t['id'] for t in fused_tasks]}.\n"
            f"Deterministic verify_wave.py pre-audit:\n"
            f"{json.dumps(fused_preaudit, indent=2, ensure_ascii=False)}\n"
            f"Verify acceptance criteria, wiring, and git ownership violations in addition to global QA & OWASP.\n"
        )
    return (
        f"Full Repository QA, Regression & OWASP/CWE Security Audit in workspace '{workspace}' (run '{run_dir}').\n"
        f"You are READ-ONLY on application code.\n"
        f"Automated `run_bomber_checks.py` results (executed in parallel):\n"
        f"{json.dumps(bomber_data, indent=2, ensure_ascii=False)}\n"
        f"{fused_section}\n"
        f"Perform semantic OWASP Top 10 / CWE review of the git diff. Write the concise report to "
        f"'{run_dir}/06-bomber-qa-security-attempt-{bomber_data.get('qa_attempt', 1)}.md' and return "
        f"verdict PASSED or FAILED (with exact `hotfix_tasks` if FAILED) via finish()."
    )


async def run_lemmings_dag_workflow() -> Dict[str, Any]:
    ws_raw = args.get("workspace") or (WORKSPACES[0] if WORKSPACES else ".")
    workspace = Path(ws_raw).resolve()
    run_id = args.get("run_id")
    if not run_id:
        raise ValueError("Workflow Args must include 'run_id'.")

    run_dir = workspace / ".lemmings" / "runs" / str(run_id)
    max_concurrency = int(args.get("max_concurrency", 6))
    max_iters = int(args.get("max_loop_iterations", 25))

    log(f"Starting Lemmings DAG workflow for run '{run_id}' in '{workspace}'")

    fused_pending_task_ids: List[str] = []
    fused_pending_tasks: List[Dict[str, Any]] = []
    qa_passed = False

    for iteration in range(1, max_iters + 1):
        sched = _run_py_json(
            STATE_MANAGER,
            ["next-ready-tasks", "--run-dir", str(run_dir), "--max-concurrency", str(max_concurrency)],
        )
        status = sched.get("status")
        log(f"[Iter {iteration}] DAG Scheduler status={status} verified={sched.get('verified_count')}/{sched.get('total_tasks')}")

        if status == "HALTED":
            return {
                "ok": False,
                "status": "HALTED",
                "halted_tasks": sched.get("halted_tasks", []),
                "tokens": tokens_used(),
            }

        if status == "TASKS_READY":
            tasks = sched.get("executable_tasks", [])
            phase(f"Build Batch ({', '.join(t['id'] for t in tasks)})")
            for t in tasks:
                _run_py_json(
                    STATE_MANAGER,
                    ["update-task", "--run-dir", str(run_dir), "--task-id", t["id"], "--status", "IN_PROGRESS"],
                )

            results = await parallel(
                tasks,
                lambda t: agent(
                    _build_builder_prompt(workspace, run_dir, t),
                    schema=BUILDER_SCHEMA,
                    role=f"Builder {t['id']} ({t['recommended_model']})",
                    type_name="lemming-builder",
                    workspace="inherit",
                    model=t["recommended_model"],
                ),
            )
            for t, res in zip(tasks, results):
                _run_py_json(
                    STATE_MANAGER,
                    [
                        "update-task",
                        "--run-dir",
                        str(run_dir),
                        "--task-id",
                        t["id"],
                        "--status",
                        "DEV_DONE",
                        "--summary-json",
                        json.dumps(res, ensure_ascii=False),
                    ],
                )
            continue

        if status == "INSPECTION_READY":
            ready_tasks = sched.get("ready_for_inspection", [])
            task_ids = [t["id"] for t in ready_tasks]

            # Fused Final Gate optimization: skip separate Inspector on the final remaining batch
            if sched.get("can_use_fused_final_gate"):
                log(f"Eligible for Fused Final Gate (Inspector + Bomber) on {task_ids}")
                fused_pending_tasks = ready_tasks
                fused_pending_task_ids = task_ids
                status = "ALL_TASKS_VERIFIED"
            else:
                phase(f"Zero-Trust Inspect ({', '.join(task_ids)})")
                preaudit = _run_py_json(
                    VERIFY_WAVE,
                    [
                        "--workspace",
                        str(workspace),
                        "--run-dir",
                        str(run_dir),
                        "--task-ids",
                        ",".join(task_ids),
                    ],
                )
                insp_model = sched.get("inspector_recommended_model", "pro")
                insp_res = await agent(
                    _build_inspector_prompt(workspace, run_dir, ready_tasks, preaudit),
                    schema=INSPECTOR_SCHEMA,
                    role=f"Inspector ({', '.join(task_ids)})",
                    type_name="lemming-inspector",
                    workspace="inherit",
                    model=insp_model,
                )
                for v in insp_res.get("verdicts", []):
                    _run_py_json(
                        STATE_MANAGER,
                        [
                            "update-task",
                            "--run-dir",
                            str(run_dir),
                            "--task-id",
                            v["task_id"],
                            "--status",
                            v["status"],
                            "--feedback",
                            v["feedback"],
                        ],
                    )
                continue

        if status == "ALL_TASKS_VERIFIED":
            phase("Stage 5: Global QA & Security (Bomber)")
            fused_preaudit = None
            if fused_pending_task_ids:
                # Run ownership & diff anti-pattern check without duplicating unit test execution
                fused_preaudit = _run_py_json(
                    VERIFY_WAVE,
                    [
                        "--workspace",
                        str(workspace),
                        "--run-dir",
                        str(run_dir),
                        "--task-ids",
                        ",".join(fused_pending_task_ids),
                        "--skip-tests",
                    ],
                )

            bomber_data = _run_py_json(
                BOMBER_CHECKS,
                ["--workspace", str(workspace), "--run-dir", str(run_dir)],
            )
            bomber_model = sched.get("bomber_recommended_model", "pro")
            bomber_res = await agent(
                _build_bomber_prompt(workspace, run_dir, bomber_data, fused_pending_tasks, fused_preaudit),
                schema=BOMBER_SCHEMA,
                role=f"Bomber QA Attempt {bomber_data.get('qa_attempt', 1)}",
                type_name="lemming-bomber",
                workspace="inherit",
                model=bomber_model,
            )

            qa_args = [
                "record-qa",
                "--run-dir",
                str(run_dir),
                "--verdict",
                bomber_res["verdict"],
                "--summary",
                bomber_res["summary"],
            ]
            if bomber_res["verdict"] == "PASSED" and fused_pending_task_ids:
                qa_args.extend(["--verify-tasks", ",".join(fused_pending_task_ids)])

            qa_rec = _run_py_json(STATE_MANAGER, qa_args)
            fused_pending_task_ids = []
            fused_pending_tasks = []

            if qa_rec.get("action") == "PROCEED_TO_DEPLOY_OR_FINISH":
                qa_passed = True
                break
            elif qa_rec.get("action") == "CREATE_HOTFIX_WAVE":
                hf_tasks = bomber_res.get("hotfix_tasks") or []
                if not hf_tasks:
                    raise RuntimeError("Bomber returned FAILED without hotfix_tasks for auto-healing.")
                _run_py_json(
                    STATE_MANAGER,
                    ["add-hotfix-wave", "--run-dir", str(run_dir), "--tasks-json", json.dumps(hf_tasks)],
                )
                log(f"Auto-Healing: created Hotfix Wave with {[t['id'] for t in hf_tasks]}")
                continue
            else:
                return {
                    "ok": False,
                    "status": "QA_CIRCUIT_BREAKER",
                    "summary": bomber_res.get("summary"),
                    "tokens": tokens_used(),
                }

    if not qa_passed:
        raise RuntimeError(f"Workflow reached max_loop_iterations ({max_iters}) without completing QA.")

    # Stage 6: Deterministic Floater Short-Circuit
    phase("Stage 6: Deploy Evaluation & Final Summary")
    dep_eval = _run_py_json(
        STATE_MANAGER,
        ["evaluate-deploy", "--workspace", str(workspace), "--run-dir", str(run_dir)],
    )
    if dep_eval.get("should_invoke_floater"):
        floater_res = await agent(
            f"Run pre-flight check, deploy to '{dep_eval['environment']}' (NEVER production), "
            f"run smoke test, write 07-floater-deploy-{dep_eval['environment']}.md, and call record-deploy "
            f"for workspace '{workspace}', run '{run_dir}'.",
            schema=FLOATER_SCHEMA,
            role=f"Floater Deploy ({dep_eval['environment']})",
            type_name="lemming-floater",
            workspace="inherit",
            model=dep_eval.get("recommended_model", "flash"),
        )
        log(f"Floater verdict: {floater_res['verdict']} ({floater_res['environment']})")
    else:
        log(f"Floater short-circuited deterministically: {dep_eval.get('reason')}")

    final_res = _run_py_json(
        STATE_MANAGER,
        [
            "finalize-run",
            "--run-dir",
            str(run_dir),
            "--overwrite-summary",
        ],
    )
    log(f"Run finalized: {final_res.get('final_summary')}")
    return {
        "ok": True,
        "run_id": run_id,
        "status": final_res.get("status"),
        "final_summary": final_res.get("final_summary"),
        "deploy_short_circuited": dep_eval.get("short_circuited", False),
        "tokens": tokens_used(),
    }


result = await run_lemmings_dag_workflow()
print(json.dumps(result, indent=2, ensure_ascii=False))
