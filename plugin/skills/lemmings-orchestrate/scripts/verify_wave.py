#!/usr/bin/env python3
"""
Lemmings Squad — Deterministic Wave & Task Pre-Auditor (verify_wave.py)

Used by `lemming-inspector` (and fused `lemming-bomber` final gate) to perform
zero-trust static & dynamic checks on tasks in `03-backlog.json`:
  1. Verifies existence and non-emptiness of all `target_files` and `test_files`.
  2. Enforces Strict File Ownership via real `git diff` / `git status` against
     the run/wave baseline (flagging out-of-scope edits outside `.lemmings/`).
  3. Scans ONLY git-diff added lines (or full file for new/untracked/non-git files)
     for incomplete code / anti-patterns (TODO, FIXME, HACK, NotImplementedError,
     comment/explicit placeholder stubs) — avoiding false positives on legacy TODOs
     and UI attributes such as `<input placeholder="..." />`.
  4. Executes each task's `verification_cmd` in parallel via ThreadPoolExecutor
     and captures exit code, duration, and output tail.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

ANTI_PATTERN_REGEXES = [
    ("TODO_MARKER", re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")),
    (
        "NOT_IMPLEMENTED",
        re.compile(r"\bNotImplementedError\b|throw\s+new\s+Error\(['\"]Not implemented", re.IGNORECASE),
    ),
    (
        "PLACEHOLDER_STUB",
        re.compile(
            r"(?:^\s*(?:#|//|/\*|\*|<!--).*\bplaceholder\b|\b(?:implement\s+later|mock\s+implementation|stub\s+implementation|placeholder\s+implementation|dummy\s+implementation)\b)",
            re.IGNORECASE,
        ),
    ),
]

HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _run_git(workspace: Path, args: List[str], timeout_sec: int = 15) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode, proc.stdout
    except Exception:
        return 1, ""


def is_git_repo(workspace: Path) -> bool:
    rc, out = _run_git(workspace, ["rev-parse", "--is-inside-work-tree"])
    return rc == 0 and out.strip().lower() == "true"


def has_git_head(workspace: Path) -> bool:
    rc, _ = _run_git(workspace, ["rev-parse", "--verify", "HEAD"])
    return rc == 0


def is_git_tracked(workspace: Path, rel_path: str) -> bool:
    rc, _ = _run_git(workspace, ["ls-files", "--error-unmatch", "--", rel_path])
    return rc == 0


def get_git_added_lines(
    workspace: Path, rel_path: str, baseline_commit: Optional[str] = None
) -> Optional[List[Tuple[int, str]]]:
    """
    Return [(line_number, line_content)] for added lines in `rel_path` relative to
    `baseline_commit` (or HEAD). Returns None when full-file scanning should be used
    (non-git workspace, untracked file, or repo with no commits).
    """
    if not is_git_repo(workspace) or not is_git_tracked(workspace, rel_path):
        return None

    ref = baseline_commit if baseline_commit else ("HEAD" if has_git_head(workspace) else None)
    if not ref:
        return None

    rc, diff_out = _run_git(workspace, ["diff", "--unified=0", ref, "--", rel_path])
    if rc != 0:
        return None

    added: List[Tuple[int, str]] = []
    cur_line = 0
    for raw in diff_out.splitlines():
        if raw.startswith("+++") or raw.startswith("---"):
            continue
        m = HUNK_HEADER_RE.match(raw)
        if m:
            cur_line = int(m.group(1))
            continue
        if raw.startswith("+"):
            added.append((cur_line, raw[1:]))
            cur_line += 1
    return added


def get_git_changed_files(
    workspace: Path, baseline_commit: Optional[str] = None
) -> Tuple[bool, Set[str]]:
    """
    Return (git_available, changed_rel_paths) covering modified tracked files
    (vs baseline_commit or HEAD) plus untracked non-ignored files.
    """
    if not is_git_repo(workspace):
        return False, set()

    changed: Set[str] = set()
    ref = baseline_commit if baseline_commit else ("HEAD" if has_git_head(workspace) else None)
    if ref:
        rc, out = _run_git(workspace, ["diff", "--name-only", ref])
        if rc == 0:
            for line in out.splitlines():
                norm = line.strip().replace("\\", "/")
                if norm:
                    changed.add(norm)
    else:
        rc, out = _run_git(workspace, ["diff", "--cached", "--name-only"])
        if rc == 0:
            for line in out.splitlines():
                norm = line.strip().replace("\\", "/")
                if norm:
                    changed.add(norm)

    rc_u, out_u = _run_git(workspace, ["ls-files", "--others", "--exclude-standard"])
    if rc_u == 0:
        for line in out_u.splitlines():
            norm = line.strip().replace("\\", "/")
            if norm:
                changed.add(norm)

    return True, changed


def scan_lines_for_antipatterns(lines: List[Tuple[int, str]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for idx, line in lines:
        for rule_name, pattern in ANTI_PATTERN_REGEXES:
            if pattern.search(line):
                findings.append(
                    {
                        "line": idx,
                        "rule": rule_name,
                        "snippet": line.strip()[:200],
                    }
                )
    return findings


def scan_file_for_antipatterns(
    workspace: Path, rel_path: str, baseline_commit: Optional[str] = None
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Scan added diff lines when inside git and file is tracked; otherwise scan full file.
    Returns (scan_mode, findings) where scan_mode is 'git_diff' or 'full_file'.
    """
    diff_lines = get_git_added_lines(workspace, rel_path, baseline_commit=baseline_commit)
    if diff_lines is not None:
        return "git_diff", scan_lines_for_antipatterns(diff_lines)

    file_path = (workspace / rel_path).resolve()
    try:
        raw_lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception as exc:
        return "full_file", [{"line": 0, "rule": "READ_ERROR", "snippet": str(exc)}]

    numbered = list(enumerate(raw_lines, start=1))
    return "full_file", scan_lines_for_antipatterns(numbered)


def run_verification_command(cmd: str, cwd: Path, timeout_sec: int = 120) -> Dict[str, Any]:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        elapsed = round(time.monotonic() - start, 2)
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return {
            "command": cmd,
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "duration_sec": elapsed,
            "output_tail": combined.strip()[-2000:],
        }
    except subprocess.TimeoutExpired:
        elapsed = round(time.monotonic() - start, 2)
        return {
            "command": cmd,
            "exit_code": -1,
            "passed": False,
            "duration_sec": elapsed,
            "output_tail": f"Command timed out after {timeout_sec}s: {cmd}",
        }


def _resolve_baseline_and_dirty(
    run_dir: Path, backlog: Dict[str, Any], target_wave: Optional[Dict[str, Any]], explicit_baseline: Optional[str]
) -> Tuple[Optional[str], Set[str]]:
    baseline = explicit_baseline
    preexisting_dirty: Set[str] = set()

    if target_wave:
        if not baseline:
            baseline = target_wave.get("baseline_commit")
        for f in target_wave.get("baseline_dirty_files", []) or []:
            preexisting_dirty.add(str(f).replace("\\", "/"))

    status_path = run_dir / "00-run-status.json"
    if status_path.exists():
        try:
            st = json.loads(status_path.read_text(encoding="utf-8"))
            git_meta = st.get("git_metadata", {}) or {}
            if not baseline:
                baseline = git_meta.get("baseline_commit") or git_meta.get("head_commit")
            for f in git_meta.get("baseline_dirty_files", []) or []:
                preexisting_dirty.add(str(f).replace("\\", "/"))
        except Exception:
            pass

    if not baseline:
        baseline = backlog.get("baseline_commit")

    return baseline, preexisting_dirty


def audit_wave(
    workspace: Path,
    run_dir: Path,
    wave_number: Optional[int] = None,
    task_ids: Optional[List[str]] = None,
    run_tests: bool = True,
    baseline_commit: Optional[str] = None,
    max_workers: int = 6,
) -> Dict[str, Any]:
    backlog_path = run_dir / "03-backlog.json"
    if not backlog_path.exists():
        raise FileNotFoundError(f"Backlog not found: {backlog_path}")

    backlog = json.loads(backlog_path.read_text(encoding="utf-8"))
    target_wave: Optional[Dict[str, Any]] = None
    tasks_to_audit: List[Dict[str, Any]] = []

    if task_ids:
        wanted = set(task_ids)
        for w in backlog.get("waves", []):
            for t in w.get("tasks", []):
                if t.get("id") in wanted:
                    tasks_to_audit.append(t)
        missing_ids = wanted - {t.get("id") for t in tasks_to_audit}
        if missing_ids:
            raise ValueError(f"Task ID(s) not found in {backlog_path}: {sorted(missing_ids)}")
    elif wave_number is not None:
        for w in backlog.get("waves", []):
            if w.get("wave_number") == wave_number:
                target_wave = w
                break
        if not target_wave:
            raise ValueError(f"Wave {wave_number} not found in {backlog_path}")
        tasks_to_audit = list(target_wave.get("tasks", []))
    else:
        raise ValueError("Either --wave or --task-ids must be provided.")

    resolved_baseline, baseline_dirty_files = _resolve_baseline_and_dirty(
        run_dir, backlog, target_wave, baseline_commit
    )

    # Strict File Ownership verification against git working tree / diff
    git_available, git_changed_files = get_git_changed_files(workspace, baseline_commit=resolved_baseline)
    allowed_run_files: Set[str] = set()
    for w in backlog.get("waves", []):
        for t in w.get("tasks", []):
            # Allow files from audited tasks, already verified tasks, or active concurrent tasks in this run
            if (
                t in tasks_to_audit
                or t.get("status") in ("VERIFIED", "DEV_DONE", "IN_PROGRESS")
            ):
                for f in t.get("target_files", []) + t.get("test_files", []):
                    allowed_run_files.add(str(f).replace("\\", "/"))

    ownership_violations: List[str] = []
    if git_available:
        for fpath in sorted(git_changed_files):
            if fpath.startswith(".lemmings/") or fpath == ".lemmings" or fpath.startswith(".git/"):
                continue
            if fpath in baseline_dirty_files:
                continue
            if fpath not in allowed_run_files:
                ownership_violations.append(fpath)

    # Run verification commands in parallel across tasks
    test_results_by_task: Dict[str, Optional[Dict[str, Any]]] = {}
    if run_tests:
        cmds_to_run = [
            (t["id"], t["verification_cmd"])
            for t in tasks_to_audit
            if t.get("verification_cmd")
        ]
        if cmds_to_run:
            worker_count = min(max_workers, len(cmds_to_run))
            with ThreadPoolExecutor(max_workers=worker_count) as pool:
                future_map = {
                    pool.submit(run_verification_command, cmd, workspace): tid
                    for tid, cmd in cmds_to_run
                }
                for fut in as_completed(future_map):
                    tid = future_map[fut]
                    test_results_by_task[tid] = fut.result()

    task_audits: List[Dict[str, Any]] = []
    all_deterministic_checks_passed = len(ownership_violations) == 0

    for task in tasks_to_audit:
        t_id = task.get("id")
        target_files = task.get("target_files", [])
        test_files = task.get("test_files", [])
        missing_files: List[str] = []
        empty_files: List[str] = []
        antipatterns: Dict[str, List[Dict[str, Any]]] = {}
        scan_modes: Dict[str, str] = {}

        for rel_path in target_files + test_files:
            abs_p = (workspace / rel_path).resolve()
            if not abs_p.exists():
                missing_files.append(rel_path)
            elif abs_p.is_file() and abs_p.stat().st_size == 0:
                empty_files.append(rel_path)

        for rel_path in target_files:
            abs_p = (workspace / rel_path).resolve()
            if abs_p.exists() and abs_p.is_file():
                mode, hits = scan_file_for_antipatterns(
                    workspace, rel_path, baseline_commit=resolved_baseline
                )
                scan_modes[rel_path] = mode
                if hits:
                    antipatterns[rel_path] = hits

        builder_report_rel = task.get("builder_report_file")
        builder_report_exists = bool(task.get("builder_summary")) or (
            bool(builder_report_rel) and (workspace / builder_report_rel).exists()
        )

        test_result = test_results_by_task.get(t_id) if run_tests else None

        deterministic_pass = (
            len(missing_files) == 0
            and len(empty_files) == 0
            and len(antipatterns) == 0
            and (test_result["passed"] if test_result is not None else True)
        )
        if not deterministic_pass:
            all_deterministic_checks_passed = False

        task_audits.append(
            {
                "task_id": t_id,
                "title": task.get("title"),
                "reported_status": task.get("status"),
                "builder_report_file": builder_report_rel,
                "builder_report_exists": builder_report_exists,
                "missing_files": missing_files,
                "empty_files": empty_files,
                "scan_modes": scan_modes,
                "antipattern_findings": antipatterns,
                "verification_execution": test_result,
                "deterministic_checks_passed": deterministic_pass,
                "acceptance_criteria_to_verify": task.get("acceptance_criteria", []),
            }
        )

    return {
        "ok": True,
        "run_id": backlog.get("run_id"),
        "wave_number": wave_number,
        "audited_task_ids": [t.get("id") for t in tasks_to_audit],
        "git_checked": git_available,
        "baseline_commit": resolved_baseline,
        "ownership_violations": ownership_violations,
        "parallel_tests_executed": run_tests,
        "all_deterministic_checks_passed": all_deterministic_checks_passed,
        "tasks": task_audits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Lemmings Squad Zero-Trust Wave & Task Pre-Auditor")
    parser.add_argument("--workspace", required=True, help="Target repository root path")
    parser.add_argument("--run-dir", required=True, help="Path to .lemmings/runs/<run-id>")
    parser.add_argument("--wave", type=int, default=None, help="Wave number to audit")
    parser.add_argument(
        "--task-ids",
        default=None,
        help="Comma-separated Task IDs to audit (for DAG Ready-Queue scheduling)",
    )
    parser.add_argument(
        "--baseline-commit",
        default=None,
        help="Optional git baseline commit ref for diff-scoped anti-pattern and ownership checks",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip executing verification_cmd (only run file, ownership & anti-pattern checks)",
    )
    args = parser.parse_args()
    try:
        parsed_task_ids = (
            [t.strip() for t in args.task_ids.split(",") if t.strip()]
            if args.task_ids
            else None
        )
        report = audit_wave(
            workspace=Path(args.workspace).resolve(),
            run_dir=Path(args.run_dir).resolve(),
            wave_number=args.wave,
            task_ids=parsed_task_ids,
            run_tests=not args.skip_tests,
            baseline_commit=args.baseline_commit,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
