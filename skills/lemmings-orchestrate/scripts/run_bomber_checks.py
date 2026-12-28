#!/usr/bin/env python3
"""
Lemmings Squad — Full Repository QA & Security Scanner (run_bomber_checks.py)

Used by `lemming-bomber` once backlog waves are `VERIFIED` (or as a fused final
gate in `fast_track` / single-wave runs) to execute:
  1. All configured global QA commands in `03-backlog.json` with stage-level
     parallelism:
       - Phase 1 (serial): `install`
       - Phase 2 (parallel): `lint`, `typecheck`, `unit_test`, `security_scan`
       - Phase 3 (parallel): `build`, `integration_test`
  2. Batched git-diff-scoped static security & vulnerability scan (SAST / OWASP / CWE)
     across all files created or modified by the run (falling back to full file for
     untracked/non-git files), avoiding false positives such as JS `RegExp.exec()`.
  3. Safe (`shell=False`) detection and optional execution (`--run-ecosystem-sast`) of
     local ecosystem scanners (`semgrep`, `gitleaks`, `bandit`, `npm audit`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _cerberus_bridge  # noqa: E402
import _git_audit  # noqa: E402

QA_STAGE_ORDER = [
    ("install", "Install / Setup"),
    ("lint", "Lint"),
    ("typecheck", "Typecheck"),
    ("unit_test", "Unit Tests"),
    ("integration_test", "Integration / E2E Tests"),
    ("security_scan", "Dependency / Security Audit"),
    ("build", "Build"),
]

# Execution batches: Phase 1 serial install -> Phase 2 parallel static+unit -> Phase 3 parallel build+integration
QA_EXECUTION_PHASES: List[List[Tuple[str, str]]] = [
    [("install", "Install / Setup")],
    [
        ("lint", "Lint"),
        ("typecheck", "Typecheck"),
        ("unit_test", "Unit Tests"),
        ("security_scan", "Dependency / Security Audit"),
    ],
    [
        ("build", "Build"),
        ("integration_test", "Integration / E2E Tests"),
    ],
]

SECURITY_PATTERNS = [
    (
        "CWE-798_HARDCODED_SECRET",
        "HIGH",
        re.compile(
            r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|private[_-]?key|password)\s*[:=]\s*['\"][A-Za-z0-9_\-./+=]{12,}['\"]"
        ),
    ),
    (
        "CWE-798_PRIVATE_KEY_BLOCK",
        "CRITICAL",
        re.compile(r"-----BEGIN (RSA |EC |OPENSSH |PRIVATE )?KEY-----"),
    ),
    (
        "CWE-94_UNSAFE_EVAL_EXEC",
        "HIGH",
        # Negative lookbehind (?<!\.) excludes safe method calls like RegExp.exec() or stmt.exec()
        re.compile(r"(?<!\.)\b(eval|exec)\s*\("),
    ),
    (
        "CWE-78_UNSAFE_SHELL_EXEC",
        "HIGH",
        re.compile(r"\b(?:os\.system|child_process\s*\.\s*exec)\s*\("),
    ),
    (
        "CWE-79_UNSAFE_INNER_HTML",
        "MEDIUM",
        re.compile(r"\b(dangerouslySetInnerHTML|innerHTML\s*=)"),
    ),
    (
        "CWE-89_POTENTIAL_SQL_INJECTION",
        "HIGH",
        re.compile(
            r"(?i)(SELECT|INSERT|UPDATE|DELETE)\s+.*(\+\s*[a-zA-Z_]|f['\"].*\{.*\}|%s.*%\s*\()"
        ),
    ),
]


def run_shell_step(key: str, label: str, cmd: str, cwd: Path, timeout_sec: int = 300) -> Dict[str, Any]:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
        elapsed = round(time.monotonic() - start, 2)
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return {
            "stage": key,
            "label": label,
            "command": cmd,
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "duration_sec": elapsed,
            "output_tail": combined.strip()[-3000:],
        }
    except subprocess.TimeoutExpired:
        elapsed = round(time.monotonic() - start, 2)
        return {
            "stage": key,
            "label": label,
            "command": cmd,
            "exit_code": -1,
            "passed": False,
            "duration_sec": elapsed,
            "output_tail": f"Command timed out after {timeout_sec}s: {cmd}",
        }


def run_argv_step(key: str, label: str, argv: List[str], cwd: Path, timeout_sec: int = 300) -> Dict[str, Any]:
    """Execute a command safely without a shell (`shell=False`) to prevent OS command injection."""
    display_cmd = " ".join(shlex.quote(a) for a in argv)
    start = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            shell=False,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        elapsed = round(time.monotonic() - start, 2)
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return {
            "stage": key,
            "label": label,
            "command": display_cmd,
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "duration_sec": elapsed,
            "output_tail": combined.strip()[-3000:],
        }
    except subprocess.TimeoutExpired:
        elapsed = round(time.monotonic() - start, 2)
        return {
            "stage": key,
            "label": label,
            "command": display_cmd,
            "exit_code": -1,
            "passed": False,
            "duration_sec": elapsed,
            "output_tail": f"Command timed out after {timeout_sec}s: {display_cmd}",
        }


def detect_ecosystem_scanners(workspace: Path, touched_files: Set[str]) -> List[Dict[str, Any]]:
    """
    Detect available local ecosystem SAST / secret / dependency scanners.
    Every scanner provides an explicit `argv` list for safe `shell=False` execution
    and a shell-escaped `command` string for display.
    """
    detected: List[Dict[str, Any]] = []
    py_files = sorted(f for f in touched_files if f.endswith(".py") and (workspace / f).is_file())
    if shutil.which("gitleaks"):
        argv = ["gitleaks", "detect", "--no-git", "--source", ".", "--redact"]
        detected.append(
            {
                "tool": "gitleaks",
                "argv": argv,
                "command": " ".join(shlex.quote(a) for a in argv),
                "scope": "secrets",
            }
        )
    if shutil.which("semgrep"):
        argv = ["semgrep", "scan", "--config", "auto", "--error", "--quiet"]
        detected.append(
            {
                "tool": "semgrep",
                "argv": argv,
                "command": " ".join(shlex.quote(a) for a in argv),
                "scope": "sast",
            }
        )
    if py_files and shutil.which("bandit"):
        argv = ["bandit", "-ll", "-q", "--", *py_files]
        detected.append(
            {
                "tool": "bandit",
                "argv": argv,
                "command": " ".join(shlex.quote(a) for a in argv),
                "scope": "python-sast",
            }
        )
    if (workspace / "package-lock.json").exists() and shutil.which("npm"):
        argv = ["npm", "audit", "--audit-level=high"]
        detected.append(
            {
                "tool": "npm-audit",
                "argv": argv,
                "command": " ".join(shlex.quote(a) for a in argv),
                "scope": "js-dependencies",
            }
        )
    return detected


def scan_files_for_vulnerabilities(
    workspace: Path,
    rel_files: Set[str],
    baseline_commit: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    findings: List[Dict[str, Any]] = []
    scan_modes: Dict[str, str] = {}
    sorted_files = sorted(str(f).replace("\\", "/") for f in rel_files)

    existing_files: List[str] = []
    for f in sorted_files:
        abs_p = _git_audit.resolve_safe_workspace_file(workspace, f)
        if abs_p.exists() and abs_p.is_file():
            existing_files.append(f)
    git_available = _git_audit.is_git_repo(workspace)
    resolved_ref = _git_audit.resolve_git_ref(workspace, baseline_commit) if git_available else None
    batched_diffs = _git_audit.batch_get_git_added_lines(
        workspace,
        existing_files,
        baseline_commit=baseline_commit,
        git_available=git_available,
        resolved_ref=resolved_ref,
    )

    for rel_path in existing_files:
        abs_path = _git_audit.resolve_safe_workspace_file(workspace, rel_path)
        diff_lines = batched_diffs.get(rel_path)
        if diff_lines is not None:
            scan_modes[rel_path] = "git_diff"
            numbered_lines = diff_lines
        else:
            scan_modes[rel_path] = "full_file"
            try:
                raw_lines = abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
            except Exception:
                continue
            numbered_lines = list(enumerate(raw_lines, start=1))

        for line_num, line in numbered_lines:
            stripped = line.strip()
            if (
                stripped.startswith("#")
                or stripped.startswith("//")
                or stripped.startswith("/*")
                or stripped.startswith("*")
            ):
                continue
            for rule_id, severity, regex in SECURITY_PATTERNS:
                if regex.search(line):
                    findings.append(
                        {
                            "file": rel_path,
                            "line": line_num,
                            "rule_id": rule_id,
                            "severity": severity,
                            "snippet": stripped[:200],
                        }
                    )
    return findings, scan_modes


def execute_bomber_suite(
    workspace: Path,
    run_dir: Path,
    baseline_commit: Optional[str] = None,
    run_ecosystem_sast: bool = False,
    cerberus_mode: Optional[str] = None,
    include_cerberus_context: bool = False,
) -> Dict[str, Any]:
    backlog_path = run_dir / "03-backlog.json"
    if not backlog_path.exists():
        raise FileNotFoundError(f"Backlog not found: {backlog_path}")

    backlog = json.loads(backlog_path.read_text(encoding="utf-8"))
    qa_commands = backlog.get("config", {}).get("qa_commands", {}) or {}
    resolved_baseline, _, baseline_warnings = _git_audit.resolve_baseline_and_dirty(
        run_dir, backlog, target_wave=None, explicit_baseline=baseline_commit
    )

    results_by_stage: Dict[str, Dict[str, Any]] = {}
    all_commands_passed = True
    wall_start = time.monotonic()

    for phase_stages in QA_EXECUTION_PHASES:
        active_stages = []
        for key, label in phase_stages:
            cmd = qa_commands.get(key)
            if not cmd or str(cmd).strip().lower() in ("null", "none", "n/a", ""):
                continue
            active_stages.append((key, label, str(cmd)))

        if not active_stages:
            continue

        if len(active_stages) == 1:
            key, label, cmd = active_stages[0]
            res = run_shell_step(key, label, cmd, workspace)
            results_by_stage[key] = res
            if not res["passed"]:
                all_commands_passed = False
        else:
            with ThreadPoolExecutor(max_workers=len(active_stages)) as pool:
                future_map = {
                    pool.submit(run_shell_step, key, label, cmd, workspace): key
                    for key, label, cmd in active_stages
                }
                for fut in as_completed(future_map):
                    key = future_map[fut]
                    res = fut.result()
                    results_by_stage[key] = res
                    if not res["passed"]:
                        all_commands_passed = False

    # Preserve deterministic QA_STAGE_ORDER in output list
    command_results: List[Dict[str, Any]] = [
        results_by_stage[key] for key, _ in QA_STAGE_ORDER if key in results_by_stage
    ]

    touched_files: Set[str] = set()
    for wave in backlog.get("waves", []):
        for task in wave.get("tasks", []):
            for f in task.get("target_files", []):
                touched_files.add(f)

    ecosystem_scanners = detect_ecosystem_scanners(workspace, touched_files)
    ecosystem_sast_results: List[Dict[str, Any]] = []
    if run_ecosystem_sast and not qa_commands.get("security_scan") and ecosystem_scanners:
        offline_scanners = [s for s in ecosystem_scanners if s["tool"] in ("bandit", "gitleaks")]
        for sc in offline_scanners:
            res = run_argv_step(
                f"sast_{sc['tool']}",
                f"Ecosystem SAST ({sc['tool']})",
                sc["argv"],
                workspace,
            )
            ecosystem_sast_results.append(res)
            if not res["passed"]:
                all_commands_passed = False

    sast_findings, scan_modes = scan_files_for_vulnerabilities(
        workspace, touched_files, baseline_commit=resolved_baseline
    )
    high_or_critical = [f for f in sast_findings if f["severity"] in ("HIGH", "CRITICAL")]

    overall_passed = all_commands_passed and len(high_or_critical) == 0
    attempt_number = int(backlog.get("qa_attempts", 0)) + 1
    total_wall_sec = round(time.monotonic() - wall_start, 2)

    cerberus_gate = _cerberus_bridge.build_cerberus_context(
        workspace=workspace,
        touched_files=touched_files,
        backlog=backlog,
        mode_override=cerberus_mode,
        include_prompt_block=include_cerberus_context,
    )

    return {
        "ok": True,
        "run_id": backlog.get("run_id"),
        "qa_attempt": attempt_number,
        "overall_passed": overall_passed,
        "all_commands_passed": all_commands_passed,
        "parallel_execution": True,
        "total_wall_duration_sec": total_wall_sec,
        "baseline_commit": resolved_baseline,
        "baseline_warnings": baseline_warnings,
        "command_results": command_results,
        "touched_files_scanned": sorted(touched_files),
        "scan_modes": scan_modes,
        "security_findings": sast_findings,
        "blocking_security_findings_count": len(high_or_critical),
        "ecosystem_scanners_detected": ecosystem_scanners,
        "ecosystem_sast_results": ecosystem_sast_results,
        "cerberus_gate": cerberus_gate,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Lemmings Squad Full QA & Security Scanner")
    parser.add_argument("--workspace", required=True, help="Target repository root path")
    parser.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    parser.add_argument(
        "--baseline-commit",
        default=None,
        help="Optional git baseline commit ref for diff-scoped SAST scanning",
    )
    parser.add_argument(
        "--run-ecosystem-sast",
        action="store_true",
        help="Run available offline local SAST tools (bandit, gitleaks) safely via argv (shell=False)",
    )
    parser.add_argument(
        "--cerberus-gate",
        default=None,
        choices=["auto", "enabled", "disabled"],
        help="Override Cerberus Three-Headed Gate mode (auto | enabled | disabled)",
    )
    parser.add_argument(
        "--include-cerberus-context",
        action="store_true",
        help="Include inlined Cerberus reference checklists in `cerberus_gate.prompt_block`",
    )
    args = parser.parse_args()
    try:
        report = execute_bomber_suite(
            workspace=Path(args.workspace).resolve(),
            run_dir=Path(args.run_dir).resolve(),
            baseline_commit=args.baseline_commit,
            run_ecosystem_sast=args.run_ecosystem_sast,
            cerberus_mode=args.cerberus_gate,
            include_cerberus_context=args.include_cerberus_context,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
