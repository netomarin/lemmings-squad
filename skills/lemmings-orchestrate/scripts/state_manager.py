#!/usr/bin/env python3
"""
Lemmings Squad — Atomic State & Backlog DAG Manager (state_manager.py)

Provides deterministic, file-locked operations over:
  - .lemmings/runs/<run-id>/00-run-status.json
  - .lemmings/runs/<run-id>/03-backlog.json
  - .lemmings/runs/<run-id>/03-backlog.md

Security & Integrity Guarantees:
  1. Exclusive file locking via fcntl.flock() on a dedicated .lock file.
  2. Path traversal prevention (rejects '..' or absolute paths escaping workspace).
  3. Atomic write-then-rename via tempfile + os.replace().
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, Generator, List, Set, Tuple

try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:  # POSIX
    msvcrt = None  # type: ignore[assignment]

VALID_TASK_STATUSES = {
    "PENDING",
    "IN_PROGRESS",
    "DEV_DONE",
    "VERIFIED",
    "FAILED_VALIDATION",
    "HALTED",
}

RUN_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
TASK_ID_PATTERN = re.compile(r"^TASK-[0-9A-Za-z_-]+$")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def validate_safe_relative_path(rel_path: str, field_name: str = "path") -> str:
    """Ensure a relative path does not contain '..' traversal segments or start with '/'."""
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError(f"Invalid empty {field_name}.")
    normalized = rel_path.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if normalized.startswith("/") or ".." in parts:
        raise ValueError(
            f"Security violation in {field_name}: path traversal or absolute path not allowed ('{rel_path}')."
        )
    return normalized


def validate_run_id(run_id: str) -> str:
    if not run_id or ".." in run_id or "/" in run_id or "\\" in run_id or not RUN_ID_PATTERN.match(run_id):
        raise ValueError(f"Security violation: invalid run_id '{run_id}'.")
    return run_id


@contextmanager
def file_lock(run_dir: Path) -> Generator[None, None, None]:
    """Acquire an exclusive cross-platform lock on <run_dir>/.state.lock (fcntl on POSIX, msvcrt on Windows)."""
    run_dir.mkdir(parents=True, exist_ok=True)
    lock_path = run_dir / ".state.lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    locked_windows = False
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        elif msvcrt is not None:
            # Ensure lock file has at least 1 byte for Windows msvcrt.locking
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            deadline = time.monotonic() + 30.0
            while True:
                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    locked_windows = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for lock on {lock_path}")
                    time.sleep(0.05)
        yield
    finally:
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
            elif msvcrt is not None and locked_windows:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(fd)


def atomic_write_text(target_path: Path, content: str) -> None:
    """Write content to a temporary file in the same directory and atomically replace target_path."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, str(target_path))
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def atomic_write_json(target_path: Path, data: Dict[str, Any]) -> None:
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    atomic_write_text(target_path, content)


def read_json(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def recommend_task_model(task: Dict[str, Any], config: Dict[str, Any] | None = None) -> str:
    """
    Model Tiering ("Fast on first try, Heavy on retry"):
      - Explicit task["model"] wins if provided.
      - Retries (attempts >= 1) or high-complexity / security-sensitive tasks escalate to 'pro'.
      - Standard first-attempt tasks use 'flash' for 2-4x lower latency.
    """
    if task.get("model"):
        return str(task["model"])
    tier_cfg = (config or {}).get("model_tiering", {}) or {}
    if int(task.get("attempts", 0)) >= 1:
        return str(tier_cfg.get("builder_retry", "pro"))
    if task.get("complexity") == "high" or bool(task.get("security_sensitive", False)):
        return str(tier_cfg.get("builder_high_complexity", "pro"))
    return str(tier_cfg.get("builder_initial", "flash"))


def _partition_wave_collisions(waves: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Split any wave containing overlapping target_files/test_files into sequential
    collision-free waves so parallel builders never require risky worktree merges.
    Returns (repartitioned_waves, collision_log).
    """
    new_waves: List[Dict[str, Any]] = []
    collision_log: List[Dict[str, Any]] = []

    for wave in sorted(waves, key=lambda w: w.get("wave_number", 0)):
        remaining = list(wave.get("tasks", []))
        sub_index = 0
        orig_num = wave.get("wave_number", 1)
        orig_title = wave.get("title", f"Wave {orig_num}")

        while remaining:
            batch: List[Dict[str, Any]] = []
            deferred: List[Dict[str, Any]] = []
            used_files: Dict[str, str] = {}

            for task in remaining:
                t_id = str(task.get("id", ""))
                t_files = {
                    str(f).replace("\\", "/")
                    for f in (task.get("target_files", []) + task.get("test_files", []))
                }
                overlapping = sorted(t_files & set(used_files.keys()))
                if overlapping and batch:
                    collided_with = sorted({used_files[f] for f in overlapping})
                    deps = list(task.get("depends_on", []) or [])
                    for cid in collided_with:
                        if cid and cid != t_id and cid not in deps:
                            deps.append(cid)
                    task["depends_on"] = deps
                    deferred.append(task)
                    collision_log.append(
                        {
                            "original_wave": orig_num,
                            "deferred_task_id": t_id,
                            "colliding_files": overlapping,
                            "collided_with": collided_with,
                        }
                    )
                else:
                    batch.append(task)
                    for f in t_files:
                        used_files[f] = t_id

            sub_wave = dict(wave)
            sub_wave["tasks"] = batch
            sub_wave["title"] = orig_title if sub_index == 0 else f"{orig_title} (Auto-Partition {sub_index + 1})"
            sub_wave["isolation_mode"] = "inherit"
            sub_wave["file_collision_detected"] = False
            new_waves.append(sub_wave)
            remaining = deferred
            sub_index += 1

    for idx, w in enumerate(new_waves, start=1):
        w["wave_number"] = idx

    return new_waves, collision_log


def validate_and_enrich_backlog(
    backlog: Dict[str, Any], collision_policy: str = "auto_partition"
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Validate 03-backlog.json structure, DAG dependencies (including cycle detection),
    and path safety.

    collision_policy:
      - 'auto_partition' (default): automatically splits same-wave file collisions
        into sequential collision-free waves (`isolation_mode: 'inherit'`).
      - 'reject': fails validation if any two tasks in the same wave overlap files.
      - 'share': legacy fallback setting `isolation_mode: 'share'`.
    """
    errors: List[str] = []

    run_id = backlog.get("run_id", "")
    try:
        validate_run_id(run_id)
    except ValueError as e:
        errors.append(str(e))

    for path_field in ("spec_path", "plan_path"):
        val = backlog.get(path_field, "")
        try:
            validate_safe_relative_path(val, path_field)
        except ValueError as e:
            errors.append(str(e))

    waves = backlog.get("waves")
    if not isinstance(waves, list) or not waves:
        errors.append("Backlog must contain a non-empty 'waves' list.")
        return backlog, errors

    # First pass: validate wave structure and individual task fields
    seen_wave_numbers: Set[int] = set()
    seen_task_ids: Set[str] = set()
    for wave in waves:
        wave_num = wave.get("wave_number")
        if not isinstance(wave_num, int) or wave_num < 1:
            errors.append(f"Invalid wave_number: {wave_num}")
            continue
        if wave_num in seen_wave_numbers:
            errors.append(f"Duplicate wave_number: {wave_num}")
        seen_wave_numbers.add(wave_num)

        tasks = wave.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            errors.append(f"Wave {wave_num} must have a non-empty 'tasks' list.")
            continue

        for task in tasks:
            t_id = task.get("id", "")
            if not TASK_ID_PATTERN.match(str(t_id)):
                errors.append(f"Invalid task id '{t_id}' in wave {wave_num}. Expected 'TASK-XX'.")
            if t_id in seen_task_ids:
                errors.append(f"Duplicate task id '{t_id}'.")
            seen_task_ids.add(t_id)

            if not task.get("title"):
                errors.append(f"Task {t_id} is missing 'title'.")
            if not task.get("description"):
                errors.append(f"Task {t_id} is missing 'description'.")
            if not task.get("verification_cmd"):
                errors.append(f"Task {t_id} is missing 'verification_cmd' (planned test command).")

            criteria = task.get("acceptance_criteria")
            if not isinstance(criteria, list) or not criteria:
                errors.append(f"Task {t_id} must have at least one item in 'acceptance_criteria'.")

            target_files = task.get("target_files")
            if not isinstance(target_files, list) or not target_files:
                errors.append(f"Task {t_id} must have a non-empty 'target_files' list.")
                target_files = []

            test_files = task.get("test_files")
            if test_files is None:
                task["test_files"] = []
                test_files = []

            for fpath in set(target_files) | set(test_files):
                try:
                    validate_safe_relative_path(fpath, f"{t_id}.files")
                except ValueError as e:
                    errors.append(str(e))

            task.setdefault("depends_on", [])
            task.setdefault("status", "PENDING")
            task.setdefault("attempts", 0)
            task.setdefault("inspector_history", [])

    if errors:
        return backlog, errors

    # Collision handling across waves
    auto_repartitioned: List[Dict[str, Any]] = []
    if collision_policy == "auto_partition":
        waves, auto_repartitioned = _partition_wave_collisions(waves)
        backlog["waves"] = waves
        if auto_repartitioned:
            backlog["auto_repartitioned_collisions"] = auto_repartitioned
    else:
        for wave in waves:
            w_num = wave.get("wave_number")
            wave_files_seen: Dict[str, str] = {}
            collision_detected = False
            for task in wave.get("tasks", []):
                t_id = str(task.get("id", ""))
                for fpath in set(task.get("target_files", [])) | set(task.get("test_files", [])):
                    norm_f = str(fpath).replace("\\", "/")
                    if norm_f in wave_files_seen and wave_files_seen[norm_f] != t_id:
                        collision_detected = True
                        if collision_policy == "reject":
                            errors.append(
                                f"File collision in Wave {w_num}: '{norm_f}' is shared by {wave_files_seen[norm_f]} and {t_id}. "
                                f"Move one task to a later wave."
                            )
                    wave_files_seen[norm_f] = t_id
            wave["file_collision_detected"] = collision_detected
            if collision_detected and collision_policy == "share":
                wave["isolation_mode"] = "share"
            else:
                wave.setdefault("isolation_mode", "inherit")

    # Populate default report paths & wave statuses after any auto-partitioning
    task_to_wave: Dict[str, int] = {}
    all_tasks: Dict[str, Dict[str, Any]] = {}
    compact_reports = bool((backlog.get("config") or {}).get("compact_reports", True))

    for wave in backlog.get("waves", []):
        w_num = wave["wave_number"]
        wave.setdefault("title", f"Wave {w_num}")
        wave.setdefault("isolation_mode", "inherit")
        wave.setdefault("file_collision_detected", False)
        for task in wave.get("tasks", []):
            t_id = task["id"]
            task_to_wave[t_id] = w_num
            all_tasks[t_id] = task
            if not compact_reports and not task.get("builder_report_file"):
                task["builder_report_file"] = f".lemmings/runs/{run_id}/04-wave-{w_num}-builder-{t_id}.md"
            else:
                task.setdefault(
                    "builder_report_file",
                    f".lemmings/runs/{run_id}/04-wave-{w_num}-builder-{t_id}.md" if not compact_reports else None,
                )
        wave["status"] = compute_wave_status(wave.get("tasks", []))

    # Second pass: validate DAG dependencies (no unknown tasks, no cycles, deps in earlier waves)
    for t_id, task in all_tasks.items():
        w_num = task_to_wave[t_id]
        for dep_id in task.get("depends_on", []):
            if dep_id not in all_tasks:
                errors.append(f"Task {t_id} depends on unknown task '{dep_id}'.")
                continue
            dep_wave = task_to_wave[dep_id]
            if dep_wave >= w_num:
                errors.append(
                    f"DAG violation: Task {t_id} (Wave {w_num}) depends on {dep_id} (Wave {dep_wave}). "
                    f"Dependencies must belong to strictly earlier waves (< {w_num})."
                )

    # Explicit cycle detection (DFS 3-color) for safety
    color: Dict[str, int] = {tid: 0 for tid in all_tasks}

    def _has_cycle(node: str) -> bool:
        color[node] = 1
        for dep in all_tasks[node].get("depends_on", []):
            if dep not in all_tasks:
                continue
            if color[dep] == 1:
                return True
            if color[dep] == 0 and _has_cycle(dep):
                return True
        color[node] = 2
        return False

    for tid in all_tasks:
        if color[tid] == 0 and _has_cycle(tid):
            errors.append(f"DAG cycle detected involving task '{tid}'.")
            break

    return backlog, errors


def compute_wave_status(tasks: List[Dict[str, Any]]) -> str:
    statuses = [t.get("status", "PENDING") for t in tasks]
    if any(s == "HALTED" for s in statuses):
        return "HALTED"
    if all(s == "VERIFIED" for s in statuses):
        return "VERIFIED"
    if any(s == "FAILED_VALIDATION" for s in statuses):
        return "FAILED_VALIDATION"
    if all(s in ("DEV_DONE", "VERIFIED") for s in statuses):
        return "DEV_DONE"
    if any(s in ("IN_PROGRESS", "DEV_DONE", "VERIFIED") for s in statuses):
        return "IN_PROGRESS"
    return "PENDING"


def compute_backlog_status(waves: List[Dict[str, Any]], current_status: str) -> str:
    wave_statuses = [w.get("status", "PENDING") for w in waves]
    if any(s == "HALTED" for s in wave_statuses):
        return "HALTED"
    if all(s == "VERIFIED" for s in wave_statuses):
        if current_status in ("QA_PASSED", "COMPLETED"):
            return current_status
        return "ALL_VERIFIED"
    if any(s != "PENDING" for s in wave_statuses):
        return "IN_PROGRESS"
    return "READY"


def render_backlog_markdown(backlog: Dict[str, Any]) -> str:
    """Render 03-backlog.md from 03-backlog.json."""
    run_id = backlog.get("run_id", "")
    plan_path = backlog.get("plan_path", f".lemmings/runs/{run_id}/02-implementation-plan.md")
    status = backlog.get("status", "READY")
    updated = now_iso()

    lines: List[str] = [
        "---",
        f'run_id: "{run_id}"',
        'step: "03-backlog"',
        f'source_plan: "{plan_path}"',
        f'backlog_json: ".lemmings/runs/{run_id}/03-backlog.json"',
        f'status: "{status}"',
        f'updated_at: "{updated}"',
        "---",
        "",
        f"# Backlog de Execução em Ondas (DAG): `{run_id}`",
        "",
        "> Este arquivo é gerado e sincronizado automaticamente a partir de [`03-backlog.json`](./03-backlog.json).",
        "",
        "## 1. Resumo de Ondas e Isolamento",
        "",
        "| Onda (`Wave`) | Título | Modo de Isolamento (`Workspace`) | Colisão de Arquivos? | Total de Tasks | Status da Onda |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for wave in backlog.get("waves", []):
        w_num = wave.get("wave_number")
        w_title = wave.get("title", f"Wave {w_num}")
        iso = wave.get("isolation_mode", "inherit")
        collision = "Sim (`share`)" if wave.get("file_collision_detected") else "Não (`inherit`)"
        tasks = wave.get("tasks", [])
        w_status = wave.get("status", "PENDING")
        lines.append(
            f"| **Wave {w_num}** | {w_title} | `{iso}` | {collision} | {len(tasks)} | `{w_status}` |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 2. Matriz de Tasks, Critérios de Aceite e Testes Planejados",
        "",
    ])

    for wave in backlog.get("waves", []):
        w_num = wave.get("wave_number")
        w_title = wave.get("title", f"Wave {w_num}")
        iso = wave.get("isolation_mode", "inherit")
        w_status = wave.get("status", "PENDING")
        lines.append(f"### Wave {w_num}: {w_title} (`isolation_mode: {iso}` | Status: `{w_status}`)")
        lines.append("")

        for task in wave.get("tasks", []):
            t_id = task.get("id")
            t_title = task.get("title")
            t_status = task.get("status", "PENDING")
            checkbox = "[x]" if t_status == "VERIFIED" else "[ ]"
            deps = ", ".join(f"`{d}`" for d in task.get("depends_on", [])) or "Nenhuma"
            target_files = ", ".join(f"`{f}`" for f in task.get("target_files", []))
            test_files = ", ".join(f"`{f}`" for f in task.get("test_files", [])) or "Incluído em target_files"
            ver_cmd = task.get("verification_cmd", "")
            attempts = task.get("attempts", 0)
            builder_rep = task.get("builder_report_file") or "N/A"

            lines.append(f"- {checkbox} **`{t_id}` — {t_title}** (`{t_status}`, Tentativas: `{attempts}`)")
            lines.append(f"  - **Descrição:** {task.get('description', '')}")
            lines.append(f"  - **Dependências (`depends_on`):** {deps}")
            lines.append(f"  - **Arquivos-Alvo (`target_files`):** {target_files}")
            lines.append(f"  - **Arquivos de Teste (`test_files`):** {test_files}")
            lines.append(f"  - **Comando de Teste (`verification_cmd`):** `{ver_cmd}`")
            lines.append(f"  - **Relatório do Builder:** `{builder_rep}`")
            lines.append("  - **Critérios de Aceite:**")
            for crit in task.get("acceptance_criteria", []):
                crit_box = "[x]" if t_status == "VERIFIED" else "[ ]"
                lines.append(f"    - {crit_box} {crit}")
            if task.get("inspector_history"):
                last_entry = task["inspector_history"][-1]
                lines.append(
                    f"  - **Último Parecer do Inspector (Tentativa {last_entry.get('attempt')} - `{last_entry.get('verdict')}`):** "
                    f"{last_entry.get('feedback')} (`{last_entry.get('report_file')}`)"
                )
            lines.append("")

    return "\n".join(lines)


def sync_run_status(run_dir: Path, backlog: Dict[str, Any], current_step_override: str | None = None) -> None:
    status_path = run_dir / "00-run-status.json"
    run_id = backlog.get("run_id", run_dir.name)
    if status_path.exists():
        run_status = read_json(status_path)
    else:
        spec_src = backlog.get("spec_path", f".lemmings/runs/{run_id}/00-request-spec.md")
        is_synth = spec_src.endswith("00-request-spec.md")
        run_status = {
            "run_id": run_id,
            "spec_source": spec_src,
            "execution_mode": backlog.get("execution_mode", "full"),
            "current_step": "03_BACKLOG_READY",
            "status": "IN_PROGRESS",
            "auto_approve": False,
            "deploy_target": backlog.get("config", {}).get("deploy", {}).get("environment", "none"),
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "artifacts": {
                "synthesized_spec": spec_src if is_synth else None,
                "scout_reports": [f".lemmings/runs/{run_id}/01-scout-report.md"],
                "implementation_plan": backlog.get("plan_path", f".lemmings/runs/{run_id}/02-implementation-plan.md"),
                "backlog_json": f".lemmings/runs/{run_id}/03-backlog.json",
                "backlog_md": f".lemmings/runs/{run_id}/03-backlog.md",
                "builder_reports": [],
                "inspector_reports": [],
                "bomber_reports": [],
                "floater_report": None,
                "final_summary": None,
            },
        }

    run_status.setdefault("execution_mode", backlog.get("execution_mode", "full"))
    run_status["updated_at"] = now_iso()
    if current_step_override:
        run_status["current_step"] = current_step_override

    b_status = backlog.get("status", "READY")
    if b_status == "HALTED":
        run_status["status"] = "HALTED"
    elif b_status == "COMPLETED":
        run_status["status"] = "COMPLETED"
    else:
        run_status["status"] = "IN_PROGRESS"

    artifacts = run_status.setdefault("artifacts", {})
    if (run_dir / "00-request-spec.md").exists():
        artifacts["synthesized_spec"] = f".lemmings/runs/{run_id}/00-request-spec.md"
    artifacts["backlog_json"] = f".lemmings/runs/{run_id}/03-backlog.json"
    artifacts["backlog_md"] = f".lemmings/runs/{run_id}/03-backlog.md"

    builder_reports: List[str] = []
    inspector_reports: List[str] = []
    for wave in backlog.get("waves", []):
        for task in wave.get("tasks", []):
            if task.get("status") in ("DEV_DONE", "VERIFIED", "FAILED_VALIDATION") and task.get("builder_report_file"):
                rep = task["builder_report_file"]
                if rep not in builder_reports:
                    builder_reports.append(rep)
            for insp in task.get("inspector_history", []):
                irep = insp.get("report_file")
                if irep and irep not in inspector_reports:
                    inspector_reports.append(irep)

    artifacts["builder_reports"] = builder_reports
    artifacts["inspector_reports"] = inspector_reports
    bomber_reports: List[str] = []
    for qa_entry in backlog.get("qa_history", []):
        brep = qa_entry.get("report_file")
        if brep and brep not in bomber_reports:
            bomber_reports.append(brep)
    artifacts["bomber_reports"] = bomber_reports

    deploy_hist = backlog.get("deploy_history", [])
    if deploy_hist:
        artifacts["floater_report"] = deploy_hist[-1].get("report_file")

    if backlog.get("final_summary_file"):
        artifacts["final_summary"] = backlog["final_summary_file"]

    atomic_write_json(status_path, run_status)


def render_synthesized_spec_markdown(run_id: str, prompt: str, mode: str, created_at: str) -> str:
    return "\n".join(
        [
            "---",
            f'run_id: "{run_id}"',
            'step: "00-request-spec"',
            f'execution_mode: "{mode}"',
            'source_type: "synthesized_from_interview"',
            f'created_at: "{created_at}"',
            "---",
            "",
            f"# Especificação Sintetizada: `{run_id}`",
            "",
            "## 1. Pedido Original e Objetivo",
            prompt.strip() or "Alteração solicitada pelo usuário via chat.",
            "",
            "## 2. Contexto Descoberto no Código (Codebase Pre-Check)",
            "- *(Preenchido pelo Commander após inspeção rápida ou entrevista Grill-Me)*",
            "",
            "## 3. Decisões Confirmadas (Entrevista Grill-Me)",
            "- *(Decisões e guardrails acordados com o usuário)*",
            "",
            "## 4. Critérios de Aceite Verificáveis (Given / When / Then)",
            "- **[AC-01]:** A alteração atende integralmente aos requisitos acordados e passa nos testes planejados.",
            "",
        ]
    )


def register_workspace_globally(workspace: Path) -> None:
    """Register workspace path in ~/.lemmings/workspaces.json for multi-repo local dashboard discovery."""
    try:
        reg_file = Path.home() / ".lemmings" / "workspaces.json"
        data: Dict[str, Any] = {"workspaces": []}
        if reg_file.exists():
            try:
                data = json.loads(reg_file.read_text(encoding="utf-8"))
            except Exception:
                data = {"workspaces": []}
        ws_list: List[str] = data.get("workspaces", [])
        ws_str = str(workspace.resolve())
        if ws_str not in ws_list:
            ws_list.append(ws_str)
            data["workspaces"] = ws_list
            data["updated_at"] = now_iso()
            atomic_write_json(reg_file, data)
    except Exception:
        pass


def _run_git_text(workspace: Path, args: List[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(workspace), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


def collect_git_dirty_files(workspace: Path) -> List[str]:
    """Capture pre-existing dirty/untracked files outside `.lemmings/` at run start."""
    raw = _run_git_text(workspace, ["status", "--porcelain"])
    dirty: List[str] = []
    for line in raw.splitlines():
        if len(line) < 4:
            continue
        fpath = line[3:].strip()
        if " -> " in fpath:
            fpath = fpath.split(" -> ", 1)[-1].strip()
        fpath = fpath.strip('"').replace("\\", "/")
        if fpath and not fpath.startswith(".lemmings/") and fpath != ".lemmings":
            dirty.append(fpath)
    return sorted(set(dirty))


def collect_git_metadata(workspace: Path) -> Dict[str, Any]:
    """Capture developer identity, repository name, branch, HEAD commit SHA, and baseline dirty files."""
    user_name = _run_git_text(workspace, ["config", "user.name"]) or os.environ.get("USER", "developer")
    user_email = _run_git_text(workspace, ["config", "user.email"]) or f"{user_name}@local"
    remote_url = _run_git_text(workspace, ["config", "--get", "remote.origin.url"])
    branch = _run_git_text(workspace, ["rev-parse", "--abbrev-ref", "HEAD"]) or "main"
    head_commit = _run_git_text(workspace, ["rev-parse", "HEAD"])
    email_domain = user_email.split("@")[-1] if "@" in user_email else "local"
    dirty_files = collect_git_dirty_files(workspace)

    return {
        "developer": {
            "name": user_name,
            "email": user_email,
            "domain": email_domain,
        },
        "repository": {
            "name": workspace.name,
            "path": str(workspace),
            "remote_url": remote_url,
            "branch": branch,
            "head_commit": head_commit,
        },
        "baseline_commit": head_commit,
        "baseline_dirty_files": dirty_files,
        "delivered_file_hashes": {},
    }


def compute_file_hashes(workspace: Path, rel_paths: List[str]) -> Dict[str, str]:
    """Compute SHA-256 hashes for delivered files to detect subsequent manual human edits (Human Code Churn)."""
    hashes: Dict[str, str] = {}
    for rel in sorted(set(rel_paths)):
        try:
            safe_rel = validate_safe_relative_path(rel, "file")
            fpath = workspace / safe_rel
            if fpath.is_file():
                hashes[safe_rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
        except Exception:
            continue
    return hashes


def infer_work_type(text: str) -> str:
    lower = (text or "").lower()
    if any(k in lower for k in ("bug", "fix", "hotfix", "erro", "corrig", "falha", "crash", "defect")):
        return "bugfix"
    if any(k in lower for k in ("refactor", "refator", "clean", "renam", "restructur")):
        return "refactor"
    if any(k in lower for k in ("chore", "ci", "cd", "config", "deps", "doc", "readme")):
        return "chore"
    return "feature"


def find_parent_run_and_lineage(
    workspace: Path,
    current_run_id: str,
    spec_rel: str | None,
    explicit_parent: str | None = None,
    explicit_lineage: str | None = None,
    target_files: List[str] | None = None,
) -> Tuple[str | None, str, str]:
    """
    Determine (parent_run_id, spec_lineage_id, inferred_iteration_type).
    Links follow-up runs or bugfixes to the root spec lineage when:
      1. explicit_parent is provided, OR
      2. A previous run used the exact same non-synthesized spec_source, OR
      3. target_files overlap with the most recently completed run.
    """
    runs_dir = workspace / ".lemmings" / "runs"
    previous_runs: List[Dict[str, Any]] = []
    if runs_dir.is_dir():
        for d in sorted(runs_dir.iterdir()):
            if not d.is_dir() or d.name == current_run_id:
                continue
            st_file = d / "00-run-status.json"
            if st_file.exists():
                try:
                    st = read_json(st_file)
                    bg_file = d / "03-backlog.json"
                    if bg_file.exists():
                        st["_backlog"] = read_json(bg_file)
                    previous_runs.append(st)
                except Exception:
                    continue

    parent_st: Dict[str, Any] | None = None
    if explicit_parent:
        parent_st = next((r for r in previous_runs if r.get("run_id") == explicit_parent), None)
        if not parent_st:
            return explicit_parent, explicit_lineage or explicit_parent, "spec_refinement"

    if not parent_st and spec_rel and not spec_rel.endswith("00-request-spec.md"):
        matching = [r for r in previous_runs if r.get("spec_source") == spec_rel]
        if matching:
            parent_st = matching[-1]

    if not parent_st and target_files and previous_runs:
        req_files = set(target_files)
        for cand in reversed(previous_runs):
            bg = cand.get("_backlog", {})
            cand_files = {
                f
                for w in bg.get("waves", [])
                for t in w.get("tasks", [])
                for f in (t.get("target_files", []) + t.get("test_files", []))
            }
            if req_files and cand_files and (req_files & cand_files):
                parent_st = cand
                break

    if parent_st:
        parent_id = parent_st.get("run_id")
        lineage_id = explicit_lineage or parent_st.get("spec_lineage_id") or parent_id or current_run_id
        return parent_id, lineage_id, "spec_refinement"

    return None, explicit_lineage or current_run_id, "initial_delivery"


def cmd_init_run(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).resolve()
    run_id = validate_run_id(args.run_id)
    run_dir = workspace / ".lemmings" / "runs" / run_id
    mode = getattr(args, "mode", "full") or "full"
    prompt_text = getattr(args, "prompt", None)
    title_text = getattr(args, "title", None) or prompt_text or run_id

    if args.spec:
        spec_rel = validate_safe_relative_path(args.spec, "spec")
        is_synthesized = spec_rel.endswith("00-request-spec.md")
    else:
        spec_rel = f".lemmings/runs/{run_id}/00-request-spec.md"
        is_synthesized = True

    explicit_parent = getattr(args, "parent_run", None)
    explicit_lineage = getattr(args, "lineage_id", None)
    parent_run_id, spec_lineage_id, inferred_iter = find_parent_run_and_lineage(
        workspace=workspace,
        current_run_id=run_id,
        spec_rel=spec_rel,
        explicit_parent=explicit_parent,
        explicit_lineage=explicit_lineage,
    )

    work_type = getattr(args, "work_type", None) or infer_work_type(f"{run_id} {prompt_text or ''}")
    iteration_type = getattr(args, "iteration_type", None)
    if not iteration_type:
        if parent_run_id and work_type == "bugfix":
            iteration_type = "post_delivery_bugfix"
        else:
            iteration_type = inferred_iter

    register_workspace_globally(workspace)

    with file_lock(run_dir):
        now = now_iso()
        synth_spec_path = run_dir / "00-request-spec.md"
        if is_synthesized and prompt_text and not synth_spec_path.exists():
            atomic_write_text(
                synth_spec_path,
                render_synthesized_spec_markdown(run_id, prompt_text, mode, now),
            )

        initial_step = "02_FAST_TRACK_PLANNING" if mode == "fast_track" else "01_SCOUT_RECONNAISSANCE"
        status_data = {
            "run_id": run_id,
            "title": str(title_text)[:140],
            "spec_source": spec_rel,
            "spec_lineage_id": spec_lineage_id,
            "parent_run_id": parent_run_id,
            "execution_mode": mode,
            "work_type": work_type,
            "iteration_type": iteration_type,
            "current_step": initial_step,
            "status": "IN_PROGRESS",
            "auto_approve": bool(args.auto_approve),
            "deploy_target": args.deploy_target,
            "created_at": now,
            "updated_at": now,
            "alignment_metrics": {
                "grill_questions_asked": 0,
                "suggestions_offered": 0,
                "suggestions_accepted": 0,
                "suggestions_rejected": 0,
                "plan_revisions": 0,
                "interactions": [],
            },
            "git_metadata": collect_git_metadata(workspace),
            "artifacts": {
                "synthesized_spec": spec_rel if is_synthesized else None,
                "scout_reports": [],
                "implementation_plan": None,
                "backlog_json": None,
                "backlog_md": None,
                "builder_reports": [],
                "inspector_reports": [],
                "bomber_reports": [],
                "floater_report": None,
                "final_summary": None,
            },
        }
        status_path = run_dir / "00-run-status.json"
        atomic_write_json(status_path, status_data)
        print(
            json.dumps(
                {
                    "ok": True,
                    "run_dir": str(run_dir),
                    "status_file": str(status_path),
                    "spec_source": spec_rel,
                    "spec_lineage_id": spec_lineage_id,
                    "parent_run_id": parent_run_id,
                    "execution_mode": mode,
                    "work_type": work_type,
                    "iteration_type": iteration_type,
                    "current_step": initial_step,
                },
                indent=2,
            )
        )
    return 0


def cmd_validate_backlog(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    if not backlog_path.exists():
        print(json.dumps({"ok": False, "errors": [f"File not found: {backlog_path}"]}), file=sys.stderr)
        return 1

    collision_policy = getattr(args, "collision_policy", "auto_partition") or "auto_partition"
    if getattr(args, "strict_no_collisions", False):
        collision_policy = "reject"
    elif getattr(args, "allow_share_collisions", False):
        collision_policy = "share"

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        backlog, errors = validate_and_enrich_backlog(backlog, collision_policy=collision_policy)
        if errors:
            print(json.dumps({"ok": False, "errors": errors}, indent=2), file=sys.stderr)
            return 1

        backlog["status"] = compute_backlog_status(backlog["waves"], backlog.get("status", "READY"))
        atomic_write_json(backlog_path, backlog)

        md_content = render_backlog_markdown(backlog)
        md_path = run_dir / "03-backlog.md"
        atomic_write_text(md_path, md_content)

        sync_run_status(run_dir, backlog, current_step_override="03_BACKLOG_READY")
        print(
            json.dumps(
                {
                    "ok": True,
                    "run_id": backlog["run_id"],
                    "collision_policy": collision_policy,
                    "auto_repartitioned_collisions": backlog.get("auto_repartitioned_collisions", []),
                    "total_waves": len(backlog["waves"]),
                    "total_tasks": sum(len(w["tasks"]) for w in backlog["waves"]),
                    "waves_summary": [
                        {
                            "wave_number": w["wave_number"],
                            "isolation_mode": w["isolation_mode"],
                            "file_collision_detected": w["file_collision_detected"],
                            "task_ids": [t["id"] for t in w["tasks"]],
                        }
                        for w in backlog["waves"]
                    ],
                },
                indent=2,
            )
        )
    return 0


def cmd_next_wave(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    if not backlog_path.exists():
        print(json.dumps({"ok": False, "error": f"Missing {backlog_path}"}), file=sys.stderr)
        return 1

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        cfg = backlog.get("config", {}) or {}
        max_retries = cfg.get("max_task_retries", 3)

        if backlog.get("status") == "HALTED":
            print(json.dumps({"ok": True, "status": "HALTED", "wave": None}, indent=2))
            return 0

        sorted_waves = sorted(backlog.get("waves", []), key=lambda w: w["wave_number"])
        for idx, wave in enumerate(sorted_waves):
            w_status = compute_wave_status(wave.get("tasks", []))
            if w_status == "VERIFIED":
                continue
            if w_status == "HALTED":
                print(
                    json.dumps(
                        {"ok": True, "status": "HALTED", "wave_number": wave["wave_number"]},
                        indent=2,
                    )
                )
                return 0

            executable = []
            for t in wave.get("tasks", []):
                if t.get("status") in ("PENDING", "FAILED_VALIDATION") and t.get("attempts", 0) < max_retries:
                    enriched = dict(t)
                    enriched["recommended_model"] = recommend_task_model(t, cfg)
                    executable.append(enriched)

            is_last_wave = idx == len(sorted_waves) - 1
            step_status = "WAVE_DEV_DONE" if (w_status == "DEV_DONE" and not executable) else "WAVE_READY"
            print(
                json.dumps(
                    {
                        "ok": True,
                        "status": step_status,
                        "wave_number": wave["wave_number"],
                        "title": wave.get("title", f"Wave {wave['wave_number']}"),
                        "isolation_mode": wave.get("isolation_mode", "inherit"),
                        "file_collision_detected": wave.get("file_collision_detected", False),
                        "wave_status": w_status,
                        "is_final_wave": is_last_wave,
                        "can_use_fused_final_gate": is_last_wave,
                        "all_wave_tasks": wave.get("tasks", []),
                        "executable_tasks": executable,
                    },
                    indent=2,
                )
            )
            return 0

        print(json.dumps({"ok": True, "status": "ALL_WAVES_VERIFIED", "wave": None}, indent=2))
    return 0


def cmd_next_ready_tasks(args: argparse.Namespace) -> int:
    """
    DAG Ready-Queue Scheduler (eliminates Wave Barrier straggler latency).

    Returns ALL non-colliding PENDING / FAILED_VALIDATION tasks across all waves
    whose `depends_on` are 100% VERIFIED and whose files do not collide with any
    currently IN_PROGRESS / DEV_DONE task or each other, enriched with model tiering
    (`flash` on first try, `pro` on retry or high complexity).
    """
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    if not backlog_path.exists():
        print(json.dumps({"ok": False, "error": f"Missing {backlog_path}"}), file=sys.stderr)
        return 1

    max_concurrency = max(1, int(getattr(args, "max_concurrency", 6) or 6))

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        cfg = backlog.get("config", {}) or {}
        max_retries = int(cfg.get("max_task_retries", 3))

        all_tasks_with_wave: List[Tuple[int, Dict[str, Any]]] = []
        for wave in sorted(backlog.get("waves", []), key=lambda w: w.get("wave_number", 0)):
            w_num = int(wave.get("wave_number", 1))
            for task in wave.get("tasks", []):
                all_tasks_with_wave.append((w_num, task))

        if backlog.get("status") == "HALTED":
            halted_ids = [t["id"] for _, t in all_tasks_with_wave if t.get("status") == "HALTED"]
            print(
                json.dumps(
                    {
                        "ok": True,
                        "status": "HALTED",
                        "halted_tasks": halted_ids,
                        "executable_tasks": [],
                        "ready_for_inspection": [],
                    },
                    indent=2,
                )
            )
            return 0

        halted_ids = [
            t["id"]
            for _, t in all_tasks_with_wave
            if t.get("status") == "HALTED"
            or (t.get("status") == "FAILED_VALIDATION" and int(t.get("attempts", 0)) >= max_retries)
        ]
        if halted_ids:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "status": "HALTED",
                        "halted_tasks": halted_ids,
                        "executable_tasks": [],
                        "ready_for_inspection": [],
                    },
                    indent=2,
                )
            )
            return 0

        verified_ids: Set[str] = {
            t["id"] for _, t in all_tasks_with_wave if t.get("status") == "VERIFIED"
        }
        if len(verified_ids) == len(all_tasks_with_wave):
            print(
                json.dumps(
                    {
                        "ok": True,
                        "status": "ALL_TASKS_VERIFIED",
                        "status_compat": "ALL_WAVES_VERIFIED",
                        "executable_tasks": [],
                        "ready_for_inspection": [],
                        "in_progress_tasks": [],
                        "can_use_fused_final_gate": False,
                    },
                    indent=2,
                )
            )
            return 0

        in_progress_tasks: List[Dict[str, Any]] = []
        ready_for_inspection: List[Dict[str, Any]] = []
        locked_files: Set[str] = set()

        for w_num, task in all_tasks_with_wave:
            st = task.get("status", "PENDING")
            if st in ("IN_PROGRESS", "DEV_DONE"):
                for f in task.get("target_files", []) + task.get("test_files", []):
                    locked_files.add(str(f).replace("\\", "/"))
            if st == "IN_PROGRESS":
                in_progress_tasks.append({"id": task["id"], "wave_number": w_num, "title": task.get("title")})
            elif st == "DEV_DONE":
                item = dict(task)
                item["wave_number"] = w_num
                ready_for_inspection.append(item)

        executable_tasks: List[Dict[str, Any]] = []
        selected_files: Set[str] = set(locked_files)
        for w_num, task in all_tasks_with_wave:
            if len(executable_tasks) >= max_concurrency:
                break
            st = task.get("status", "PENDING")
            if st not in ("PENDING", "FAILED_VALIDATION"):
                continue
            if int(task.get("attempts", 0)) >= max_retries:
                continue
            deps = task.get("depends_on", []) or []
            if not all(d in verified_ids for d in deps):
                continue
            t_files = {
                str(f).replace("\\", "/")
                for f in (task.get("target_files", []) + task.get("test_files", []))
            }
            if t_files & selected_files:
                continue
            selected_files.update(t_files)
            enriched = dict(task)
            enriched["wave_number"] = w_num
            enriched["recommended_model"] = recommend_task_model(task, cfg)
            executable_tasks.append(enriched)

        # Fused Final Gate is eligible when all non-verified tasks are in ready_for_inspection
        # (zero pending/failed/in_progress tasks remain in the entire DAG)
        remaining_not_verified = len(all_tasks_with_wave) - len(verified_ids)
        can_use_fused_final_gate = (
            len(ready_for_inspection) > 0
            and len(ready_for_inspection) == remaining_not_verified
            and len(in_progress_tasks) == 0
        )

        if executable_tasks:
            sched_status = "TASKS_READY"
        elif ready_for_inspection:
            sched_status = "INSPECTION_READY"
        else:
            sched_status = "IN_PROGRESS_WAIT"

        print(
            json.dumps(
                {
                    "ok": True,
                    "status": sched_status,
                    "total_tasks": len(all_tasks_with_wave),
                    "verified_count": len(verified_ids),
                    "in_progress_tasks": in_progress_tasks,
                    "ready_for_inspection": ready_for_inspection,
                    "executable_tasks": executable_tasks,
                    "can_use_fused_final_gate": can_use_fused_final_gate,
                    "inspector_recommended_model": str((cfg.get("model_tiering") or {}).get("inspector", "pro")),
                    "bomber_recommended_model": str((cfg.get("model_tiering") or {}).get("bomber", "pro")),
                },
                indent=2,
            )
        )
    return 0


def cmd_update_task(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    if args.status not in VALID_TASK_STATUSES:
        raise ValueError(f"Invalid status '{args.status}'. Must be one of {sorted(VALID_TASK_STATUSES)}.")

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        max_retries = backlog.get("config", {}).get("max_task_retries", 3)
        found_task = None
        found_wave = None

        for wave in backlog.get("waves", []):
            for task in wave.get("tasks", []):
                if task.get("id") == args.task_id:
                    found_task = task
                    found_wave = wave
                    break
            if found_task:
                break

        if not found_task or not found_wave:
            print(json.dumps({"ok": False, "error": f"Task '{args.task_id}' not found."}), file=sys.stderr)
            return 1

        if args.builder_report:
            found_task["builder_report_file"] = validate_safe_relative_path(
                args.builder_report, "builder_report"
            )

        summary_json_raw = getattr(args, "summary_json", None)
        compact_summary = getattr(args, "compact_summary", None)
        parsed_summary: Any = None
        if summary_json_raw:
            parsed_summary = json.loads(summary_json_raw)
        elif compact_summary:
            parsed_summary = {"summary": compact_summary, "timestamp": now_iso()}

        if parsed_summary is not None and args.status in ("IN_PROGRESS", "DEV_DONE"):
            found_task["builder_summary"] = parsed_summary

        if args.status == "FAILED_VALIDATION":
            found_task["attempts"] = int(found_task.get("attempts", 0)) + 1
            insp_rep = (
                validate_safe_relative_path(args.inspector_report, "inspector_report")
                if args.inspector_report
                else None
            )
            entry: Dict[str, Any] = {
                "attempt": found_task["attempts"],
                "verdict": "FAILED_VALIDATION",
                "feedback": args.feedback or "Validation failed.",
                "report_file": insp_rep or "compact-json",
                "timestamp": now_iso(),
            }
            if parsed_summary is not None:
                entry["details"] = parsed_summary
            found_task.setdefault("inspector_history", []).append(entry)
            if found_task["attempts"] >= max_retries:
                found_task["status"] = "HALTED"
            else:
                found_task["status"] = "FAILED_VALIDATION"
        elif args.status == "VERIFIED":
            attempt_num = max(1, int(found_task.get("attempts", 0)) + 1)
            insp_rep = (
                validate_safe_relative_path(args.inspector_report, "inspector_report")
                if args.inspector_report
                else None
            )
            found_task["status"] = "VERIFIED"
            entry = {
                "attempt": attempt_num,
                "verdict": "VERIFIED",
                "feedback": args.feedback or "All acceptance criteria and tests verified.",
                "report_file": insp_rep or "compact-json",
                "timestamp": now_iso(),
            }
            if parsed_summary is not None:
                entry["details"] = parsed_summary
            found_task.setdefault("inspector_history", []).append(entry)
        else:
            found_task["status"] = args.status

        found_wave["status"] = compute_wave_status(found_wave["tasks"])
        backlog["status"] = compute_backlog_status(backlog["waves"], backlog.get("status", "READY"))

        atomic_write_json(backlog_path, backlog)
        atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))

        step_label = f"04_WAVE_{found_wave['wave_number']}_{found_wave['status']}"
        if backlog["status"] == "ALL_VERIFIED":
            step_label = "05_ALL_WAVES_VERIFIED"
        elif backlog["status"] == "HALTED":
            step_label = f"05_CIRCUIT_BREAKER_WAVE_{found_wave['wave_number']}"

        sync_run_status(run_dir, backlog, current_step_override=step_label)
        print(
            json.dumps(
                {
                    "ok": True,
                    "task_id": found_task["id"],
                    "task_status": found_task["status"],
                    "attempts": found_task["attempts"],
                    "wave_status": found_wave["status"],
                    "backlog_status": backlog["status"],
                },
                indent=2,
            )
        )
    return 0


def cmd_check_wave_gate(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        max_retries = backlog.get("config", {}).get("max_task_retries", 3)
        target_wave = None
        for wave in backlog.get("waves", []):
            if wave.get("wave_number") == args.wave:
                target_wave = wave
                break
        if not target_wave:
            print(json.dumps({"ok": False, "error": f"Wave {args.wave} not found."}), file=sys.stderr)
            return 1

        tasks = target_wave.get("tasks", [])
        halted = [
            t["id"]
            for t in tasks
            if t.get("status") == "HALTED"
            or (t.get("status") == "FAILED_VALIDATION" and t.get("attempts", 0) >= max_retries)
        ]
        if halted:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "gate": "CIRCUIT_BREAKER",
                        "wave_number": args.wave,
                        "halted_tasks": halted,
                    },
                    indent=2,
                )
            )
            return 0

        retry = [
            t["id"]
            for t in tasks
            if t.get("status") == "FAILED_VALIDATION" and t.get("attempts", 0) < max_retries
        ]
        if retry:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "gate": "RETRY_REQUIRED",
                        "wave_number": args.wave,
                        "retry_tasks": retry,
                    },
                    indent=2,
                )
            )
            return 0

        if all(t.get("status") == "VERIFIED" for t in tasks):
            print(json.dumps({"ok": True, "gate": "PASSED", "wave_number": args.wave}, indent=2))
            return 0

        pending = [t["id"] for t in tasks if t.get("status") != "VERIFIED"]
        print(
            json.dumps(
                {
                    "ok": True,
                    "gate": "INCOMPLETE",
                    "wave_number": args.wave,
                    "pending_tasks": pending,
                },
                indent=2,
            )
        )
    return 0


def cmd_record_qa(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    verify_tasks_raw = getattr(args, "verify_tasks", None) or ""
    verify_task_ids = [t.strip() for t in verify_tasks_raw.split(",") if t.strip()]
    fail_tasks_raw = getattr(args, "fail_tasks", None) or ""
    fail_task_ids = [t.strip() for t in fail_tasks_raw.split(",") if t.strip()]

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        run_id = backlog.get("run_id", run_dir.name)
        cfg = backlog.get("config", {}) or {}
        max_qa_retries = int(cfg.get("max_qa_retries", 2))
        max_task_retries = int(cfg.get("max_task_retries", 3))
        qa_attempts = int(backlog.get("qa_attempts", 0)) + 1
        backlog["qa_attempts"] = qa_attempts

        report_rel = (
            validate_safe_relative_path(args.report, "report")
            if args.report
            else f".lemmings/runs/{run_id}/06-bomber-qa-security-attempt-{qa_attempts}.md"
        )

        # Fused Final Gate support: atomically promote specified DEV_DONE tasks to VERIFIED on PASSED
        fused_verified: List[str] = []
        if args.verdict == "PASSED" and verify_task_ids:
            wanted = set(verify_task_ids)
            for wave in backlog.get("waves", []):
                for task in wave.get("tasks", []):
                    if task.get("id") in wanted and task.get("status") != "VERIFIED":
                        attempt_num = max(1, int(task.get("attempts", 0)) + 1)
                        task["status"] = "VERIFIED"
                        task.setdefault("inspector_history", []).append(
                            {
                                "attempt": attempt_num,
                                "verdict": "VERIFIED",
                                "feedback": args.summary or "Verified via Fused Final Gate (Inspector + Bomber).",
                                "report_file": report_rel,
                                "timestamp": now_iso(),
                            }
                        )
                        fused_verified.append(task["id"])
                wave["status"] = compute_wave_status(wave.get("tasks", []))

        # Fused Final Gate failure path: release DEV_DONE tasks back to FAILED_VALIDATION (or HALTED)
        # so next-ready-tasks never deadlocks on locked_files when retrying or hotfixing!
        fused_failed: List[str] = []
        fused_halted: List[str] = []
        if args.verdict == "FAILED" and fail_task_ids:
            wanted_fail = set(fail_task_ids)
            for wave in backlog.get("waves", []):
                for task in wave.get("tasks", []):
                    if task.get("id") in wanted_fail and task.get("status") != "VERIFIED":
                        task["attempts"] = int(task.get("attempts", 0)) + 1
                        task.setdefault("inspector_history", []).append(
                            {
                                "attempt": task["attempts"],
                                "verdict": "FAILED_VALIDATION",
                                "feedback": args.summary or "Failed Fused Final Gate (Inspector + Bomber).",
                                "report_file": report_rel,
                                "timestamp": now_iso(),
                            }
                        )
                        if task["attempts"] >= max_task_retries:
                            task["status"] = "HALTED"
                            fused_halted.append(task["id"])
                        else:
                            task["status"] = "FAILED_VALIDATION"
                            fused_failed.append(task["id"])
                wave["status"] = compute_wave_status(wave.get("tasks", []))

        cerberus_verdict = getattr(args, "cerberus_verdict", None)
        warnings_raw = getattr(args, "warnings_json", None)
        cerberus_warnings: List[str] = []
        if warnings_raw:
            parsed_w = json.loads(warnings_raw)
            if isinstance(parsed_w, list):
                cerberus_warnings = [str(w) for w in parsed_w if str(w).strip()]

        qa_entry: Dict[str, Any] = {
            "attempt": qa_attempts,
            "verdict": args.verdict,
            "report_file": report_rel,
            "summary": args.summary or "",
            "fused_verified_tasks": fused_verified,
            "fused_failed_tasks": fused_failed + fused_halted,
            "timestamp": now_iso(),
        }
        if cerberus_verdict:
            qa_entry["cerberus_verdict"] = cerberus_verdict
        if cerberus_warnings:
            qa_entry["cerberus_warnings"] = cerberus_warnings

        backlog.setdefault("qa_history", []).append(qa_entry)

        if args.verdict == "PASSED":
            backlog["status"] = "QA_PASSED"
            action = "PROCEED_TO_DEPLOY_OR_FINISH"
            step_label = "06_QA_SECURITY_PASSED"
        else:
            if qa_attempts > max_qa_retries or fused_halted:
                backlog["status"] = "HALTED"
                action = "CIRCUIT_BREAKER"
                step_label = "06_QA_CIRCUIT_BREAKER"
            elif fused_failed:
                backlog["status"] = "IN_PROGRESS"
                action = "RETRY_FAILED_TASKS"
                step_label = f"06_FUSED_GATE_FAILED_ATTEMPT_{qa_attempts}_RETRY_TASKS"
            else:
                backlog["status"] = "IN_PROGRESS"
                action = "CREATE_HOTFIX_WAVE"
                step_label = f"06_QA_FAILED_ATTEMPT_{qa_attempts}_NEEDS_HOTFIX"

        atomic_write_json(backlog_path, backlog)
        atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))
        sync_run_status(run_dir, backlog, current_step_override=step_label)
        print(
            json.dumps(
                {
                    "ok": True,
                    "qa_attempt": qa_attempts,
                    "verdict": args.verdict,
                    "cerberus_verdict": cerberus_verdict,
                    "cerberus_warnings_count": len(cerberus_warnings),
                    "action": action,
                    "fused_verified_tasks": fused_verified,
                    "fused_failed_tasks": fused_failed,
                    "fused_halted_tasks": fused_halted,
                    "report_file": report_rel,
                    "backlog_status": backlog["status"],
                },
                indent=2,
            )
        )
    return 0


def cmd_add_hotfix_wave(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    raw_tasks = json.loads(args.tasks_json)
    if isinstance(raw_tasks, dict):
        raw_tasks = [raw_tasks]
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("tasks-json must be a non-empty JSON list of task objects.")

    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        run_id = backlog.get("run_id", run_dir.name)
        waves = backlog.setdefault("waves", [])
        next_wave_num = max((w.get("wave_number", 0) for w in waves), default=0) + 1
        qa_attempt = int(backlog.get("qa_attempts", 1))

        for t in raw_tasks:
            t_id = t.get("id", f"TASK-HF{qa_attempt}")
            t["id"] = t_id
            t.setdefault("depends_on", [])
            t.setdefault("test_files", [])
            t["status"] = "PENDING"
            t["attempts"] = 0
            t["builder_report_file"] = f".lemmings/runs/{run_id}/04-wave-{next_wave_num}-builder-{t_id}.md"
            t["inspector_history"] = []

        new_wave = {
            "wave_number": next_wave_num,
            "title": f"Wave {next_wave_num} — Hotfix QA & Security (Attempt {qa_attempt})",
            "isolation_mode": "inherit",
            "file_collision_detected": False,
            "status": "PENDING",
            "tasks": raw_tasks,
        }
        waves.append(new_wave)

        backlog, errors = validate_and_enrich_backlog(backlog)
        if errors:
            print(json.dumps({"ok": False, "errors": errors}, indent=2), file=sys.stderr)
            return 1

        backlog["status"] = "IN_PROGRESS"
        atomic_write_json(backlog_path, backlog)
        atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))
        sync_run_status(run_dir, backlog, current_step_override=f"04_WAVE_{next_wave_num}_HOTFIX_READY")
        print(
            json.dumps(
                {
                    "ok": True,
                    "wave_number": next_wave_num,
                    "isolation_mode": new_wave["isolation_mode"],
                    "task_ids": [t["id"] for t in raw_tasks],
                },
                indent=2,
            )
        )
    return 0


def cmd_evaluate_deploy(args: argparse.Namespace) -> int:
    """
    Deterministic Floater Short-Circuit:
    Evaluates whether a deployment is actually requested & configured BEFORE spawning
    a `lemming-floater` LLM subagent. When deploy is disabled / 'none' / unconfigured,
    immediately records SKIPPED + lightweight report and returns `should_invoke_floater: false`.
    """
    workspace = Path(args.workspace).resolve()
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    status_path = run_dir / "00-run-status.json"

    with file_lock(run_dir):
        backlog = read_json(backlog_path) if backlog_path.exists() else {}
        run_status = read_json(status_path) if status_path.exists() else {}
        run_id = backlog.get("run_id") or run_status.get("run_id") or run_dir.name

        env_name = (
            getattr(args, "env", None)
            or run_status.get("deploy_target")
            or (backlog.get("config", {}).get("deploy", {}) or {}).get("environment")
            or "none"
        )

        cfg_path = workspace / ".lemmings" / "config.json"
        ws_cfg: Dict[str, Any] = {}
        if cfg_path.exists():
            try:
                ws_cfg = read_json(cfg_path)
            except Exception:
                ws_cfg = {}

        ws_deploy = ws_cfg.get("deploy", {}) or {}
        bg_deploy = (backlog.get("config", {}) or {}).get("deploy", {}) or {}
        strategy = ws_deploy.get("default_strategy", "on_param")
        envs = ws_deploy.get("environments", {}) or {}
        env_block = envs.get(env_name, {}) if isinstance(envs.get(env_name), dict) else {}
        deploy_cmd = str(env_block.get("command") or bg_deploy.get("command") or "").strip()

        should_skip = (
            env_name == "none"
            or strategy == "never"
            or (not deploy_cmd and not bool(bg_deploy.get("enabled", False)))
        )

        if should_skip:
            reason = (
                f"Deploy short-circuited deterministically (env='{env_name}', "
                f"strategy='{strategy}', command='{deploy_cmd or 'none'}') — skipped spawning lemming-floater."
            )
            report_rel = f".lemmings/runs/{run_id}/07-floater-deploy-none.md"
            report_abs = run_dir / "07-floater-deploy-none.md"
            atomic_write_text(
                report_abs,
                "\n".join(
                    [
                        "---",
                        f'run_id: "{run_id}"',
                        'step: "07-floater-deploy"',
                        'environment: "none"',
                        'verdict: "SKIPPED"',
                        'short_circuited: true',
                        f'recorded_at: "{now_iso()}"',
                        "---",
                        "",
                        "# Relatório de Deploy (`SKIPPED` — Short-Circuit Determinístico)",
                        "",
                        f"- **Motivo:** {reason}",
                        "",
                    ]
                ),
            )
            if backlog:
                backlog.setdefault("deploy_history", []).append(
                    {
                        "environment": "none",
                        "verdict": "SKIPPED",
                        "report_file": report_rel,
                        "summary": reason,
                        "short_circuited": True,
                        "timestamp": now_iso(),
                    }
                )
                atomic_write_json(backlog_path, backlog)
                atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))
                sync_run_status(run_dir, backlog, current_step_override="07_DEPLOY_SKIPPED")

            print(
                json.dumps(
                    {
                        "ok": True,
                        "should_invoke_floater": False,
                        "short_circuited": True,
                        "environment": "none",
                        "verdict": "SKIPPED",
                        "action": "FINALIZE_RUN",
                        "report_file": report_rel,
                        "reason": reason,
                    },
                    indent=2,
                )
            )
            return 0

        tier_cfg = (backlog.get("config", {}) or {}).get("model_tiering", {}) or {}
        print(
            json.dumps(
                {
                    "ok": True,
                    "should_invoke_floater": True,
                    "short_circuited": False,
                    "environment": env_name,
                    "deploy_cmd": deploy_cmd,
                    "recommended_model": str(tier_cfg.get("floater", "flash")),
                    "action": "INVOKE_FLOATER",
                },
                indent=2,
            )
        )
    return 0


def cmd_record_deploy(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    backlog_path = run_dir / "03-backlog.json"
    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        run_id = backlog.get("run_id", run_dir.name)
        env_name = args.env or "none"
        report_rel = (
            validate_safe_relative_path(args.report, "report")
            if args.report
            else f".lemmings/runs/{run_id}/07-floater-deploy-{env_name}.md"
        )
        backlog.setdefault("deploy_history", []).append(
            {
                "environment": env_name,
                "verdict": args.verdict,
                "report_file": report_rel,
                "summary": args.summary or "",
                "timestamp": now_iso(),
            }
        )

        if args.verdict == "FAILED":
            backlog["status"] = "HALTED"
            step_label = f"07_DEPLOY_FAILED_{env_name.upper()}"
            action = "HALTED"
        elif args.verdict == "SKIPPED":
            step_label = "07_DEPLOY_SKIPPED"
            action = "FINALIZE_RUN"
        else:
            step_label = f"07_DEPLOYED_{env_name.upper()}"
            action = "FINALIZE_RUN"

        atomic_write_json(backlog_path, backlog)
        atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))
        sync_run_status(run_dir, backlog, current_step_override=step_label)
        print(
            json.dumps(
                {
                    "ok": True,
                    "environment": env_name,
                    "verdict": args.verdict,
                    "action": action,
                    "report_file": report_rel,
                    "backlog_status": backlog["status"],
                },
                indent=2,
            )
        )
    return 0


def render_final_summary_markdown(
    run_status: Dict[str, Any], backlog: Dict[str, Any], executive_summary: str | None = None
) -> str:
    run_id = backlog.get("run_id", run_status.get("run_id", "unknown"))
    spec_path = backlog.get("spec_path", run_status.get("spec_source", ""))
    final_status = backlog.get("status", "COMPLETED")
    created_at = run_status.get("created_at", now_iso())
    completed_at = now_iso()

    waves = backlog.get("waves", [])
    total_waves = len(waves)
    all_tasks = [t for w in waves for t in w.get("tasks", [])]
    total_tasks = len(all_tasks)
    verified_tasks = sum(1 for t in all_tasks if t.get("status") == "VERIFIED")

    qa_hist = backlog.get("qa_history", [])
    qa_attempts = backlog.get("qa_attempts", len(qa_hist))
    last_qa = qa_hist[-1] if qa_hist else {}
    qa_verdict = last_qa.get("verdict", "N/A")
    last_bomber_report = last_qa.get("report_file", "N/A")
    qa_summary = last_qa.get("summary", "Suíte global de QA e segurança executada com sucesso.")
    cerberus_verdict = last_qa.get("cerberus_verdict")
    cerberus_warnings = last_qa.get("cerberus_warnings", []) or []

    deploy_hist = backlog.get("deploy_history", [])
    last_deploy = deploy_hist[-1] if deploy_hist else {}
    deploy_verdict = last_deploy.get("verdict", "SKIPPED")
    deploy_env = last_deploy.get("environment", run_status.get("deploy_target", "none"))
    floater_report = last_deploy.get("report_file", "N/A")
    deploy_summary = last_deploy.get(
        "summary",
        "Deploy ignorado conforme política configurada (`on_param` / `never`).",
    )

    exec_text = (
        executive_summary
        or f"Ciclo completo do Lemmings Squad concluído para `{spec_path}` com {verified_tasks}/{total_tasks} tasks verificadas em {total_waves} onda(s)."
    )

    lines: List[str] = [
        "# Relatório Consolidado de Execução (`08-final-summary.md`)",
        "",
        f"- **Run ID:** `{run_id}`",
        f"- **Especificação Origem:** `{spec_path}`",
        f"- **Status Final:** `{final_status}`",
        f"- **Início da Run:** `{created_at}`",
        f"- **Conclusão da Run:** `{completed_at}`",
        "",
        "---",
        "",
        "## 1. Resumo Executivo",
        "",
        exec_text,
        "",
        "| Métrica | Valor |",
        "| :--- | :--- |",
        f"| **Total de Ondas (Waves) Executadas** | `{total_waves}` |",
        f"| **Total de Tasks Concluídas (`VERIFIED`)** | `{verified_tasks} / {total_tasks}` |",
        f"| **Tentativas de QA Global & AppSec (`Bomber`)** | `{qa_attempts}` (`{qa_verdict}`) |",
        f"| **Status de Deploy (`Floater`)** | `{deploy_verdict}` (Ambiente: `{deploy_env}`) |",
        "",
        "---",
        "",
        "## 2. Entregas por Onda (Waves & Tasks)",
        "",
        "| Wave | Task ID | Título | Status | Tentativas | Arquivos Alvo | Relatório do Builder |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for w in waves:
        w_num = w.get("wave_number")
        for t in w.get("tasks", []):
            t_files = ", ".join(f"`{f}`" for f in t.get("target_files", []))
            b_rep_file = t.get("builder_report_file")
            b_sum = t.get("builder_summary")
            if b_rep_file:
                b_rep = f"`{b_rep_file}`"
            elif isinstance(b_sum, dict) and b_sum.get("summary"):
                b_rep = str(b_sum["summary"])[:120]
            else:
                b_rep = "compact-json"
            lines.append(
                f"| Wave {w_num} | `{t.get('id')}` | {t.get('title')} | `{t.get('status')}` | "
                f"{t.get('attempts', 0)} | {t_files} | {b_rep} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Qualidade Global e Segurança (`lemming-bomber`)",
            "",
            f"- **Relatório:** `{last_bomber_report}`",
            f"- **Resumo:** {qa_summary}",
        ]
    )
    if cerberus_verdict:
        lines.append(f"- **Cerberus Gate:** `{cerberus_verdict}`")
    if cerberus_warnings:
        lines.append("- **Alertas não-bloqueantes (Cerberus):**")
        for w in cerberus_warnings:
            lines.append(f"  - {w}")
    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Deploy e Homologação (`lemming-floater`)",
            "",
            f"- **Relatório:** `{floater_report}`",
            f"- **Resumo:** {deploy_summary}",
            "",
            "---",
            "",
            "## 5. Índice Completo de Artefatos Gerados na Run",
            "",
            f"- **Status Global (`00`):** `.lemmings/runs/{run_id}/00-run-status.json`",
        ]
    )

    artifacts = run_status.get("artifacts", {})
    if artifacts.get("synthesized_spec"):
        lines.append(f"- **Spec Sintetizada (`00`):** `{artifacts['synthesized_spec']}`")
    for s_rep in artifacts.get("scout_reports", []):
        lines.append(f"- **Scout (`01`):** `{s_rep}`")
    if artifacts.get("implementation_plan"):
        lines.append(f"- **Plano de Implementação (`02`):** `{artifacts['implementation_plan']}`")
    if artifacts.get("backlog_json"):
        lines.append(f"- **Backlog Estruturado (`03`):** `{artifacts['backlog_json']}` & `{artifacts.get('backlog_md', '')}`")
    for b_rep in artifacts.get("builder_reports", []):
        lines.append(f"- **Builder (`04`):** `{b_rep}`")
    for i_rep in artifacts.get("inspector_reports", []):
        lines.append(f"- **Inspector (`05`):** `{i_rep}`")
    for qa_rep in artifacts.get("bomber_reports", []):
        lines.append(f"- **Bomber QA & AppSec (`06`):** `{qa_rep}`")
    if artifacts.get("floater_report"):
        lines.append(f"- **Floater Deploy (`07`):** `{artifacts['floater_report']}`")
    lines.append(f"- **Resumo Final (`08`):** `.lemmings/runs/{run_id}/08-final-summary.md`")
    lines.append("")
    return "\n".join(lines)


def cmd_finalize_run(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    workspace = run_dir.parent.parent.parent.resolve()
    backlog_path = run_dir / "03-backlog.json"
    status_path = run_dir / "00-run-status.json"
    with file_lock(run_dir):
        backlog = read_json(backlog_path)
        run_id = backlog.get("run_id", run_dir.name)
        summary_rel = f".lemmings/runs/{run_id}/08-final-summary.md"
        summary_abs = run_dir / "08-final-summary.md"

        backlog["status"] = "COMPLETED"
        backlog["final_summary_file"] = summary_rel
        atomic_write_json(backlog_path, backlog)
        atomic_write_text(run_dir / "03-backlog.md", render_backlog_markdown(backlog))
        sync_run_status(run_dir, backlog, current_step_override="08_COMPLETED")

        run_status = read_json(status_path)
        all_files = [
            f
            for w in backlog.get("waves", [])
            for t in w.get("tasks", [])
            for f in (t.get("target_files", []) + t.get("test_files", []))
        ]
        git_meta = run_status.setdefault("git_metadata", collect_git_metadata(workspace))
        git_meta["delivered_file_hashes"] = compute_file_hashes(workspace, all_files)
        git_meta["completed_head_commit"] = _run_git_text(workspace, ["rev-parse", "HEAD"])
        run_status["completed_at"] = now_iso()
        if args.summary:
            run_status["resolution_summary"] = args.summary
        atomic_write_json(status_path, run_status)

        if not summary_abs.exists() or args.overwrite_summary:
            md_text = render_final_summary_markdown(run_status, backlog, args.summary)
            atomic_write_text(summary_abs, md_text)

    try:
        compute_workspace_metrics(workspace, persist_index=True)
    except Exception:
        pass

    print(
        json.dumps(
            {
                "ok": True,
                "run_id": run_id,
                "status": "COMPLETED",
                "current_step": "08_COMPLETED",
                "final_summary": summary_rel,
            },
            indent=2,
        )
    )
    return 0


def cmd_record_interaction(args: argparse.Namespace) -> int:
    """
    Record Pre-Code Alignment friction:
      - Grill-Me questions asked & AI recommendations accepted vs rejected
      - Plan revision requests at the 02-implementation-plan.md human approval gate
    """
    run_dir = Path(args.run_dir).resolve()
    status_path = run_dir / "00-run-status.json"
    if not status_path.exists():
        print(json.dumps({"ok": False, "error": f"Missing {status_path}"}), file=sys.stderr)
        return 1

    with file_lock(run_dir):
        st = read_json(status_path)
        align = st.setdefault(
            "alignment_metrics",
            {
                "grill_questions_asked": 0,
                "suggestions_offered": 0,
                "suggestions_accepted": 0,
                "suggestions_rejected": 0,
                "plan_revisions": 0,
                "interactions": [],
            },
        )
        interaction_type = args.type
        q_asked = max(0, int(args.questions_asked or 0))
        s_offered = max(0, int(args.suggestions_offered or 0))
        s_rejected = max(0, min(s_offered, int(args.suggestions_rejected or 0)))
        s_accepted = max(0, s_offered - s_rejected)

        if interaction_type == "grill_question":
            align["grill_questions_asked"] = align.get("grill_questions_asked", 0) + q_asked
            align["suggestions_offered"] = align.get("suggestions_offered", 0) + s_offered
            align["suggestions_rejected"] = align.get("suggestions_rejected", 0) + s_rejected
            align["suggestions_accepted"] = align.get("suggestions_accepted", 0) + s_accepted
        elif interaction_type == "plan_revision":
            align["plan_revisions"] = align.get("plan_revisions", 0) + 1
            align["suggestions_offered"] = align.get("suggestions_offered", 0) + max(1, s_offered)
            align["suggestions_rejected"] = align.get("suggestions_rejected", 0) + max(1, s_rejected)

        align.setdefault("interactions", []).append(
            {
                "type": interaction_type,
                "questions_asked": q_asked,
                "suggestions_offered": s_offered,
                "suggestions_rejected": s_rejected,
                "reason": args.reason or "",
                "timestamp": now_iso(),
            }
        )
        st["updated_at"] = now_iso()
        atomic_write_json(status_path, st)

        print(
            json.dumps(
                {
                    "ok": True,
                    "run_id": st.get("run_id", run_dir.name),
                    "alignment_metrics": align,
                },
                indent=2,
            )
        )
    return 0


def cmd_record_direct(args: argparse.Namespace) -> int:
    """
    Record a lightweight DIRECT mode resolution (when Stage 0 bypasses Lemmings Squad)
    and automatically link it to a Spec Lineage if it refines or fixes a prior run.
    """
    workspace = Path(args.workspace).resolve()
    register_workspace_globally(workspace)

    raw_files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
    safe_files: List[str] = []
    for rf in raw_files:
        try:
            safe_files.append(validate_safe_relative_path(rf, "files"))
        except ValueError:
            continue

    now = now_iso()
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    direct_id = args.run_id or f"{ts_slug}-direct"
    parent_run_id, spec_lineage_id, inferred_iter = find_parent_run_and_lineage(
        workspace=workspace,
        current_run_id=direct_id,
        spec_rel=None,
        explicit_parent=args.parent_run,
        explicit_lineage=args.lineage_id,
        target_files=safe_files,
    )

    work_type = args.work_type or infer_work_type(f"{args.title} {args.summary or ''}")
    iteration_type = args.iteration_type
    if not iteration_type:
        if parent_run_id and work_type == "bugfix":
            iteration_type = "post_delivery_bugfix"
        else:
            iteration_type = inferred_iter

    s_offered = max(0, int(args.suggestions_offered or 0))
    s_rejected = max(0, min(s_offered, int(args.suggestions_rejected or 0)))

    record = {
        "run_id": direct_id,
        "title": args.title,
        "resolution_summary": args.summary or args.title,
        "execution_mode": "direct",
        "work_type": work_type,
        "iteration_type": iteration_type,
        "parent_run_id": parent_run_id,
        "spec_lineage_id": spec_lineage_id,
        "status": "COMPLETED",
        "current_step": "08_COMPLETED_DIRECT",
        "target_files": safe_files,
        "alignment_metrics": {
            "grill_questions_asked": 1 if s_offered > 0 else 0,
            "suggestions_offered": s_offered,
            "suggestions_accepted": max(0, s_offered - s_rejected),
            "suggestions_rejected": s_rejected,
            "plan_revisions": 0,
            "interactions": [],
        },
        "git_metadata": {
            **collect_git_metadata(workspace),
            "delivered_file_hashes": compute_file_hashes(workspace, safe_files),
        },
        "created_at": now,
        "completed_at": now,
        "updated_at": now,
    }

    telemetry_dir = workspace / ".lemmings" / "telemetry"
    telemetry_dir.mkdir(parents=True, exist_ok=True)
    direct_log = telemetry_dir / "direct-runs.jsonl"
    with open(direct_log, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    try:
        compute_workspace_metrics(workspace, persist_index=True)
    except Exception:
        pass

    print(json.dumps({"ok": True, "direct_run": record}, indent=2, ensure_ascii=False))
    return 0


def _extract_markdown_title(md_path: Path) -> str:
    if not md_path.exists():
        return ""
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("# "):
                return re.sub(r"^#\s+(?:Especifica[cç][aã]o\s+Sintetizada|Plano\s+de\s+Implementa[cç][aã]o):\s*", "", s).strip("` ")
    except Exception:
        pass
    return ""


def compute_workspace_metrics(workspace: Path, persist_index: bool = True) -> Dict[str, Any]:
    """
    Scan all Lemmings runs (.lemmings/runs/*) and DIRECT executions (.lemmings/telemetry/direct-runs.jsonl),
    link Spec Lineages (initial_delivery -> spec_refinement / post_delivery_bugfix),
    detect post-run manual developer edits (Human Code Churn via SHA-256 comparison),
    and compute Story Lifecycle & Quality KPIs.
    """
    workspace = workspace.resolve()
    runs_dir = workspace / ".lemmings" / "runs"
    direct_log = workspace / ".lemmings" / "telemetry" / "direct-runs.jsonl"

    all_runs: List[Dict[str, Any]] = []

    if runs_dir.is_dir():
        for rdir in sorted(runs_dir.iterdir()):
            if not rdir.is_dir():
                continue
            st_path = rdir / "00-run-status.json"
            if not st_path.exists():
                continue
            try:
                st = read_json(st_path)
            except Exception:
                continue

            bg_path = rdir / "03-backlog.json"
            bg = read_json(bg_path) if bg_path.exists() else {}

            run_id = st.get("run_id", rdir.name)
            spec_src = st.get("spec_source", bg.get("spec_path", ""))
            title = (
                st.get("title")
                or _extract_markdown_title(rdir / "02-implementation-plan.md")
                or _extract_markdown_title(rdir / "00-request-spec.md")
                or run_id
            )

            waves = bg.get("waves", [])
            tasks = [t for w in waves for t in w.get("tasks", [])]
            target_files = sorted(
                {
                    f
                    for t in tasks
                    for f in (t.get("target_files", []) + t.get("test_files", []))
                }
            )

            total_tasks = len(tasks)
            verified_tasks = sum(1 for t in tasks if t.get("status") == "VERIFIED")
            first_pass_tasks = sum(
                1 for t in tasks if t.get("status") == "VERIFIED" and int(t.get("attempts", 1) or 1) <= 1
            )
            retried_tasks = sum(1 for t in tasks if int(t.get("attempts", 0) or 0) > 1)
            total_task_retries = sum(max(0, int(t.get("attempts", 1) or 1) - 1) for t in tasks)
            hotfix_waves = sum(
                1
                for w in waves
                if "hotfix" in str(w.get("title", "")).lower()
                or any(str(t.get("id", "")).startswith("TASK-HF") for t in w.get("tasks", []))
            )

            align = st.get("alignment_metrics") or {
                "grill_questions_asked": 0,
                "suggestions_offered": 0,
                "suggestions_accepted": 0,
                "suggestions_rejected": 0,
                "plan_revisions": 0,
                "interactions": [],
            }

            git_meta = st.get("git_metadata") or collect_git_metadata(workspace)
            delivered_hashes: Dict[str, str] = git_meta.get("delivered_file_hashes") or {}
            human_modified_files: List[str] = []
            if delivered_hashes:
                current_hashes = compute_file_hashes(workspace, list(delivered_hashes.keys()))
                for f_rel, old_hash in delivered_hashes.items():
                    cur_hash = current_hashes.get(f_rel)
                    if cur_hash and cur_hash != old_hash:
                        human_modified_files.append(f_rel)

            summary_text = st.get("resolution_summary", "")
            if not summary_text and (rdir / "08-final-summary.md").exists():
                try:
                    raw_sum = (rdir / "08-final-summary.md").read_text(encoding="utf-8")
                    m = re.search(r"## 1\. Resumo Executivo\s+(.+?)(?:\n\n|\n\|)", raw_sum, re.DOTALL)
                    if m:
                        summary_text = m.group(1).strip()
                except Exception:
                    pass

            all_runs.append(
                {
                    "run_id": run_id,
                    "workspace": str(workspace),
                    "repository_name": workspace.name,
                    "title": title,
                    "spec_source": spec_src,
                    "spec_lineage_id": st.get("spec_lineage_id") or run_id,
                    "parent_run_id": st.get("parent_run_id"),
                    "execution_mode": st.get("execution_mode", bg.get("execution_mode", "full")),
                    "work_type": st.get("work_type") or infer_work_type(f"{run_id} {title}"),
                    "iteration_type": st.get("iteration_type") or "initial_delivery",
                    "status": st.get("status", bg.get("status", "IN_PROGRESS")),
                    "current_step": st.get("current_step", "UNKNOWN"),
                    "created_at": st.get("created_at", ""),
                    "completed_at": st.get("completed_at", st.get("updated_at", "")),
                    "resolution_summary": summary_text,
                    "total_waves": len(waves),
                    "total_tasks": total_tasks,
                    "verified_tasks": verified_tasks,
                    "first_pass_tasks": first_pass_tasks,
                    "retried_tasks": retried_tasks,
                    "total_task_retries": total_task_retries,
                    "qa_attempts": int(bg.get("qa_attempts", len(bg.get("qa_history", []))) or 0),
                    "hotfix_waves": hotfix_waves,
                    "target_files": target_files,
                    "human_modified_files": human_modified_files,
                    "human_churn_rate": round(len(human_modified_files) / len(delivered_hashes), 4)
                    if delivered_hashes
                    else 0.0,
                    "alignment_metrics": align,
                    "developer": git_meta.get("developer", {}),
                    "tasks_detail": [
                        {
                            "id": t.get("id"),
                            "wave_number": w.get("wave_number"),
                            "title": t.get("title"),
                            "status": t.get("status"),
                            "attempts": t.get("attempts", 0),
                            "target_files": t.get("target_files", []),
                            "test_files": t.get("test_files", []),
                            "verification_cmd": t.get("verification_cmd", ""),
                            "last_inspector_feedback": (t.get("inspector_history") or [{}])[-1].get("feedback", ""),
                        }
                        for w in waves
                        for t in w.get("tasks", [])
                    ],
                }
            )

    if direct_log.exists():
        try:
            for line in direct_log.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                drec = json.loads(line)
                d_files = drec.get("target_files", [])
                d_git = drec.get("git_metadata", {})
                d_hashes = d_git.get("delivered_file_hashes") or {}
                d_mod: List[str] = []
                if d_hashes:
                    cur_h = compute_file_hashes(workspace, list(d_hashes.keys()))
                    for f_rel, old_h in d_hashes.items():
                        if cur_h.get(f_rel) and cur_h.get(f_rel) != old_h:
                            d_mod.append(f_rel)

                all_runs.append(
                    {
                        "run_id": drec.get("run_id"),
                        "workspace": str(workspace),
                        "repository_name": workspace.name,
                        "title": drec.get("title", drec.get("run_id")),
                        "spec_source": "DIRECT_CHAT_REQUEST",
                        "spec_lineage_id": drec.get("spec_lineage_id") or drec.get("run_id"),
                        "parent_run_id": drec.get("parent_run_id"),
                        "execution_mode": "direct",
                        "work_type": drec.get("work_type", "chore"),
                        "iteration_type": drec.get("iteration_type", "initial_delivery"),
                        "status": drec.get("status", "COMPLETED"),
                        "current_step": drec.get("current_step", "08_COMPLETED_DIRECT"),
                        "created_at": drec.get("created_at", ""),
                        "completed_at": drec.get("completed_at", ""),
                        "resolution_summary": drec.get("resolution_summary", ""),
                        "total_waves": 0,
                        "total_tasks": 1,
                        "verified_tasks": 1,
                        "first_pass_tasks": 1,
                        "retried_tasks": 0,
                        "total_task_retries": 0,
                        "qa_attempts": 0,
                        "hotfix_waves": 0,
                        "target_files": d_files,
                        "human_modified_files": d_mod,
                        "human_churn_rate": round(len(d_mod) / len(d_hashes), 4) if d_hashes else 0.0,
                        "alignment_metrics": drec.get(
                            "alignment_metrics",
                            {
                                "grill_questions_asked": 0,
                                "suggestions_offered": 0,
                                "suggestions_accepted": 0,
                                "suggestions_rejected": 0,
                                "plan_revisions": 0,
                                "interactions": [],
                            },
                        ),
                        "developer": d_git.get("developer", {}),
                        "tasks_detail": [
                            {
                                "id": "DIRECT-01",
                                "wave_number": 0,
                                "title": drec.get("title", "Direct resolution"),
                                "status": "VERIFIED",
                                "attempts": 1,
                                "target_files": d_files,
                                "test_files": [],
                                "verification_cmd": "direct",
                                "last_inspector_feedback": "",
                            }
                        ],
                    }
                )
        except Exception:
            pass

    # Group runs by spec_lineage_id to evaluate Story Lifecycles & Iterations
    lineages_map: Dict[str, List[Dict[str, Any]]] = {}
    for r in all_runs:
        lid = r.get("spec_lineage_id") or r["run_id"]
        lineages_map.setdefault(lid, []).append(r)

    # Notice: if a later run modified files that an earlier run in the same lineage delivered,
    # do not penalize the earlier run's human_modified_files for agent-driven follow-up iterations
    for lid, l_runs in lineages_map.items():
        if len(l_runs) > 1:
            later_agent_files: Set[str] = set()
            for r in reversed(l_runs):
                if later_agent_files:
                    r["human_modified_files"] = [
                        f for f in r.get("human_modified_files", []) if f not in later_agent_files
                    ]
                    denom = max(1, len(r.get("target_files", [])))
                    r["human_churn_rate"] = round(len(r["human_modified_files"]) / denom, 4)
                later_agent_files.update(r.get("target_files", []))

    spec_lineages: List[Dict[str, Any]] = []
    for lid, l_runs in lineages_map.items():
        root_run = l_runs[0]
        follow_up_runs = l_runs[1:]
        refinement_count = sum(1 for r in follow_up_runs if r.get("iteration_type") == "spec_refinement")
        bugfix_count = sum(
            1
            for r in follow_up_runs
            if r.get("iteration_type") == "post_delivery_bugfix" or r.get("work_type") == "bugfix"
        )
        offered = sum(int(r.get("alignment_metrics", {}).get("suggestions_offered", 0)) for r in l_runs)
        rejected = sum(int(r.get("alignment_metrics", {}).get("suggestions_rejected", 0)) for r in l_runs)
        plan_revs = sum(int(r.get("alignment_metrics", {}).get("plan_revisions", 0)) for r in l_runs)
        human_mods = sorted({f for r in l_runs for f in r.get("human_modified_files", [])})

        first_time_right = (
            root_run.get("status") == "COMPLETED"
            and len(follow_up_runs) == 0
            and plan_revs == 0
            and len(human_mods) == 0
        )

        diagnostics: List[str] = []
        if first_time_right:
            diagnostics.append("First-Time-Right: Entregue na 1ª execução sem bugs pós-entrega nem retrabalho manual.")
        if rejected > 0 or plan_revs > 0:
            diagnostics.append(
                f"Fricção de Alinhamento: Dev recusou {rejected}/{offered} sugestão(ões) da IA e pediu {plan_revs} revisão(ões) no plano."
            )
        if refinement_count > 0:
            diagnostics.append(
                f"Iteração de Escopo: Exigiu +{refinement_count} iteração(ões) de refinamento em cima da spec inicial."
            )
        if bugfix_count > 0:
            diagnostics.append(
                f"Defeito Pós-Entrega: Gerou {bugfix_count} correção(ões) de bug após a implementação inicial."
            )
        if human_mods:
            diagnostics.append(
                f"Retrabalho Manual no Git: Dev editou manualmente {len(human_mods)} arquivo(s) após a entrega dos agentes ({', '.join(human_mods)})."
            )

        spec_lineages.append(
            {
                "spec_lineage_id": lid,
                "workspace": str(workspace),
                "repository_name": workspace.name,
                "title": root_run.get("title", lid),
                "spec_source": root_run.get("spec_source", ""),
                "root_run_id": root_run.get("run_id"),
                "total_iterations": len(l_runs),
                "refinement_iterations": refinement_count,
                "post_delivery_bugfixes": bugfix_count,
                "suggestions_offered": offered,
                "suggestions_rejected": rejected,
                "suggestion_rejection_rate": round(rejected / offered, 4) if offered > 0 else 0.0,
                "plan_revisions": plan_revs,
                "human_modified_files": human_mods,
                "first_time_right": first_time_right,
                "diagnostics": diagnostics,
                "runs": l_runs,
            }
        )

    total_lineages = len(spec_lineages)
    ftr_count = sum(1 for l in spec_lineages if l["first_time_right"])
    total_offered = sum(l["suggestions_offered"] for l in spec_lineages)
    total_rejected = sum(l["suggestions_rejected"] for l in spec_lineages)
    total_plan_revs = sum(l["plan_revisions"] for l in spec_lineages)
    total_post_bugs = sum(l["post_delivery_bugfixes"] for l in spec_lineages)
    total_refinements = sum(l["refinement_iterations"] for l in spec_lineages)
    total_tasks_all = sum(r["total_tasks"] for r in all_runs)
    total_first_pass_tasks = sum(r["first_pass_tasks"] for r in all_runs)
    total_hotfix_waves = sum(r["hotfix_waves"] for r in all_runs)
    runs_with_human_churn = sum(1 for r in all_runs if r.get("human_modified_files"))

    summary_kpis = {
        "total_specs_or_stories": total_lineages,
        "total_runs": len(all_runs),
        "runs_by_mode": {
            "full": sum(1 for r in all_runs if r["execution_mode"] == "full"),
            "fast_track": sum(1 for r in all_runs if r["execution_mode"] == "fast_track"),
            "direct": sum(1 for r in all_runs if r["execution_mode"] == "direct"),
        },
        "first_time_right_specs": ftr_count,
        "first_time_right_rate": round(ftr_count / total_lineages, 4) if total_lineages > 0 else 0.0,
        "suggestions_offered": total_offered,
        "suggestions_rejected": total_rejected,
        "suggestion_rejection_rate": round(total_rejected / total_offered, 4) if total_offered > 0 else 0.0,
        "total_plan_revisions": total_plan_revs,
        "total_refinement_iterations": total_refinements,
        "total_post_delivery_bugfixes": total_post_bugs,
        "total_tasks": total_tasks_all,
        "first_pass_inspector_rate": round(total_first_pass_tasks / total_tasks_all, 4)
        if total_tasks_all > 0
        else 0.0,
        "total_bomber_hotfix_waves": total_hotfix_waves,
        "runs_with_human_code_churn": runs_with_human_churn,
    }

    payload = {
        "ok": True,
        "workspace": str(workspace),
        "repository_name": workspace.name,
        "generated_at": now_iso(),
        "kpis": summary_kpis,
        "spec_lineages": spec_lineages,
        "runs": all_runs,
    }

    if persist_index:
        telemetry_dir = workspace / ".lemmings" / "telemetry"
        telemetry_dir.mkdir(parents=True, exist_ok=True)
        index_path = telemetry_dir / "runs-index.jsonl"
        lines = [json.dumps(r, ensure_ascii=False) for r in all_runs]
        atomic_write_text(index_path, ("\n".join(lines) + "\n") if lines else "")

    return payload


def cmd_compute_metrics(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).resolve()
    payload = compute_workspace_metrics(workspace, persist_index=True)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lemmings Squad Atomic State & Backlog Manager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-run", help="Initialize .lemmings/runs/<run-id>/00-run-status.json")
    p_init.add_argument("--workspace", required=True, help="Target repository root path")
    p_init.add_argument("--run-id", required=True, help="Run ID (e.g., 20260929-feature-slug)")
    p_init.add_argument(
        "--spec",
        required=False,
        default=None,
        help="Relative path to the specification file (defaults to .lemmings/runs/<run-id>/00-request-spec.md when omitted)",
    )
    p_init.add_argument(
        "--prompt",
        default=None,
        help="Optional user request text to bootstrap .lemmings/runs/<run-id>/00-request-spec.md when no --spec is given",
    )
    p_init.add_argument("--title", default=None, help="Human-readable Story / Use Case title")
    p_init.add_argument(
        "--mode",
        default="full",
        choices=["full", "fast_track"],
        help="Execution mode: 'full' (Stages 1..6) or 'fast_track' (single-wave streamlined run)",
    )
    p_init.add_argument(
        "--work-type",
        default=None,
        choices=["feature", "bugfix", "refactor", "chore"],
        help="Work classification (auto-inferred if omitted)",
    )
    p_init.add_argument(
        "--iteration-type",
        default=None,
        choices=["initial_delivery", "spec_refinement", "post_delivery_bugfix"],
        help="Iteration lifecycle role in the Spec Lineage",
    )
    p_init.add_argument("--parent-run", default=None, help="Parent run_id when iterating or fixing a prior delivery")
    p_init.add_argument("--lineage-id", default=None, help="Explicit spec_lineage_id to group iterations")
    p_init.add_argument("--auto-approve", action="store_true", help="Set auto_approve=true")
    p_init.add_argument("--deploy-target", default="none", choices=["none", "test", "staging", "homolog"])
    p_init.set_defaults(func=cmd_init_run)

    p_val = sub.add_parser(
        "validate-backlog",
        help="Validate 03-backlog.json DAG, auto-partition file collisions, and render 03-backlog.md",
    )
    p_val.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_val.add_argument(
        "--collision-policy",
        default="auto_partition",
        choices=["auto_partition", "reject", "share"],
        help="How to handle same-wave file collisions (default: auto_partition into sequential waves)",
    )
    p_val.add_argument(
        "--strict-no-collisions",
        action="store_true",
        help="Shortcut for --collision-policy reject",
    )
    p_val.add_argument(
        "--allow-share-collisions",
        action="store_true",
        help="Shortcut for legacy --collision-policy share",
    )
    p_val.set_defaults(func=cmd_validate_backlog)

    p_next = sub.add_parser("next-wave", help="Return next executable wave and tasks in JSON")
    p_next.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_next.set_defaults(func=cmd_next_wave)

    p_dag = sub.add_parser(
        "next-ready-tasks",
        help="DAG Ready-Queue scheduler: return all non-colliding tasks whose dependencies are VERIFIED",
    )
    p_dag.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_dag.add_argument("--max-concurrency", type=int, default=6, help="Max concurrent tasks to dispatch")
    p_dag.set_defaults(func=cmd_next_ready_tasks)

    p_upd = sub.add_parser("update-task", help="Atomically update task status and sync 03-backlog.md")
    p_upd.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_upd.add_argument("--task-id", required=True, help="Task ID (e.g., TASK-01)")
    p_upd.add_argument("--status", required=True, choices=sorted(VALID_TASK_STATUSES))
    p_upd.add_argument("--builder-report", default=None, help="Optional relative path to 04-wave-W-builder-TASK.md")
    p_upd.add_argument("--inspector-report", default=None, help="Optional relative path to 05-wave-W-inspector-attempt-A.md")
    p_upd.add_argument("--feedback", default=None, help="Inspector validation feedback")
    p_upd.add_argument("--compact-summary", default=None, help="Concise 1-line summary (compact JSON mode)")
    p_upd.add_argument("--summary-json", default=None, help="Structured JSON evidence payload (replaces verbose MD)")
    p_upd.set_defaults(func=cmd_update_task)

    p_gate = sub.add_parser("check-wave-gate", help="Check if wave passed, needs retry, or hit circuit breaker")
    p_gate.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_gate.add_argument("--wave", required=True, type=int, help="Wave number")
    p_gate.set_defaults(func=cmd_check_wave_gate)

    p_qa = sub.add_parser("record-qa", help="Record Bomber full QA and security scan verdict")
    p_qa.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_qa.add_argument("--verdict", required=True, choices=["PASSED", "FAILED"])
    p_qa.add_argument("--report", default=None, help="Relative path to 06-bomber-qa-security-attempt-A.md")
    p_qa.add_argument("--summary", default=None, help="Summary of QA/security findings")
    p_qa.add_argument(
        "--verify-tasks",
        default=None,
        help="Comma-separated DEV_DONE Task IDs to atomically mark VERIFIED in a Fused Final Gate",
    )
    p_qa.add_argument(
        "--fail-tasks",
        default=None,
        help="Comma-separated DEV_DONE Task IDs to atomically transition to FAILED_VALIDATION when a Fused Final Gate fails",
    )
    p_qa.add_argument(
        "--cerberus-verdict",
        default=None,
        choices=["APPROVED", "APPROVED_WITH_WARNINGS", "BLOCKED"],
        help="Optional Cerberus Three-Headed Gate verdict",
    )
    p_qa.add_argument(
        "--warnings-json",
        default=None,
        help="Optional JSON list of non-blocking Cerberus warnings to preserve in 08-final-summary.md",
    )
    p_qa.set_defaults(func=cmd_record_qa)

    p_hf = sub.add_parser("add-hotfix-wave", help="Append a corrective Hotfix Wave after Bomber QA/Security failure")
    p_hf.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_hf.add_argument("--tasks-json", required=True, help="JSON string of hotfix task(s) to add")
    p_hf.set_defaults(func=cmd_add_hotfix_wave)

    p_evdep = sub.add_parser(
        "evaluate-deploy",
        help="Deterministically short-circuit Floater when deploy is disabled/none, or confirm Floater invocation",
    )
    p_evdep.add_argument("--workspace", required=True, help="Target repository root path")
    p_evdep.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_evdep.add_argument("--env", default=None, help="Optional deploy target override")
    p_evdep.set_defaults(func=cmd_evaluate_deploy)

    p_dep = sub.add_parser("record-deploy", help="Record Floater staging/test deployment verdict")
    p_dep.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_dep.add_argument("--env", default="none", help="Target environment (test, staging, homolog, none)")
    p_dep.add_argument("--verdict", required=True, choices=["DEPLOYED", "SKIPPED", "FAILED"])
    p_dep.add_argument("--report", default=None, help="Relative path to 07-floater-deploy-<env>.md")
    p_dep.add_argument("--summary", default=None, help="Summary of deployment and smoke test")
    p_dep.set_defaults(func=cmd_record_deploy)

    p_fin = sub.add_parser("finalize-run", help="Render 08-final-summary.md and mark the run as COMPLETED")
    p_fin.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_fin.add_argument("--summary", default=None, help="Executive summary text for 08-final-summary.md")
    p_fin.add_argument("--overwrite-summary", action="store_true", help="Overwrite existing 08-final-summary.md")
    p_fin.set_defaults(func=cmd_finalize_run)

    p_int = sub.add_parser(
        "record-interaction",
        help="Record Grill-Me suggestion acceptance/rejection or 02-implementation-plan revision",
    )
    p_int.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    p_int.add_argument(
        "--type",
        required=True,
        choices=["grill_question", "plan_revision"],
        help="Type of pre-code alignment interaction",
    )
    p_int.add_argument("--questions-asked", type=int, default=1, help="Number of questions posed in this step")
    p_int.add_argument("--suggestions-offered", type=int, default=1, help="Number of AI recommendations offered")
    p_int.add_argument(
        "--suggestions-rejected",
        type=int,
        default=0,
        help="Number of AI recommendations rejected/overridden by the developer",
    )
    p_int.add_argument("--reason", default="", help="Summary of developer override or requested plan adjustment")
    p_int.set_defaults(func=cmd_record_interaction)

    p_dir = sub.add_parser(
        "record-direct",
        help="Record a DIRECT mode task (resolved natively by Antigravity without Lemmings waves)",
    )
    p_dir.add_argument("--workspace", required=True, help="Target repository root path")
    p_dir.add_argument("--run-id", default=None, help="Optional custom ID")
    p_dir.add_argument("--title", required=True, help="Short title of the direct change/fix")
    p_dir.add_argument("--summary", default=None, help="Summary of how the change was resolved")
    p_dir.add_argument("--files", default="", help="Comma-separated list of touched relative file paths")
    p_dir.add_argument(
        "--work-type",
        default=None,
        choices=["feature", "bugfix", "refactor", "chore"],
        help="Work type classification",
    )
    p_dir.add_argument(
        "--iteration-type",
        default=None,
        choices=["initial_delivery", "spec_refinement", "post_delivery_bugfix"],
        help="Iteration role when linked to a previous Spec Lineage",
    )
    p_dir.add_argument("--parent-run", default=None, help="Parent run_id if fixing/refining a previous delivery")
    p_dir.add_argument("--lineage-id", default=None, help="Explicit spec_lineage_id")
    p_dir.add_argument("--suggestions-offered", type=int, default=0)
    p_dir.add_argument("--suggestions-rejected", type=int, default=0)
    p_dir.set_defaults(func=cmd_record_direct)

    p_met = sub.add_parser(
        "compute-metrics",
        help="Compute Spec Lineage diagnostics, suggestion rejection rate, post-delivery bugfixes, and human churn",
    )
    p_met.add_argument("--workspace", required=True, help="Target repository root path")
    p_met.set_defaults(func=cmd_compute_metrics)

    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
