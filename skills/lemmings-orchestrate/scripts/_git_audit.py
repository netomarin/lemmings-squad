#!/usr/bin/env python3
"""
Lemmings Squad — Shared Batched Git Diff & Baseline Helper (_git_audit.py)

Single source of truth for git repository checks, run baseline resolution
(supporting both v0.3 `git_metadata.baseline_commit` and v0.2
`git_metadata.repository.head_commit`), and batched `git diff --unified=0`
parsing (eliminating N+1 git subprocess spawns per file).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def normalize_rel_path(raw: str) -> str:
    """Normalize path separators to POSIX '/' and Unicode to NFC (handles Windows UTF-8 & macOS NFD)."""
    return unicodedata.normalize("NFC", str(raw).strip().replace("\\", "/"))


def resolve_safe_workspace_file(workspace: Path, rel_path: str) -> Path:
    """Resolve `rel_path` inside `workspace` and reject any path-traversal escape."""
    ws_root = workspace.resolve()
    abs_p = (ws_root / rel_path).resolve()
    if not abs_p.is_relative_to(ws_root):
        raise ValueError(f"Security violation: path '{rel_path}' escapes workspace root '{ws_root}'.")
    return abs_p


def run_git(workspace: Path, args: List[str], timeout_sec: int = 15) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode, proc.stdout
    except Exception:
        return 1, ""


def is_git_repo(workspace: Path) -> bool:
    rc, out = run_git(workspace, ["rev-parse", "--is-inside-work-tree"])
    return rc == 0 and out.strip().lower() == "true"


def has_git_head(workspace: Path) -> bool:
    rc, _ = run_git(workspace, ["rev-parse", "--verify", "HEAD"])
    return rc == 0


def resolve_git_ref(workspace: Path, baseline_commit: Optional[str] = None) -> Optional[str]:
    """Resolve a usable git ref once per audit (baseline_commit or HEAD)."""
    if baseline_commit:
        rc, _ = run_git(workspace, ["rev-parse", "--verify", f"{baseline_commit}^{{commit}}"])
        if rc == 0:
            return baseline_commit
    return "HEAD" if has_git_head(workspace) else None


def resolve_baseline_and_dirty(
    run_dir: Path,
    backlog: Dict[str, Any],
    target_wave: Optional[Dict[str, Any]] = None,
    explicit_baseline: Optional[str] = None,
) -> Tuple[Optional[str], Set[str], List[str]]:
    """
    Resolve (baseline_commit, preexisting_dirty_files, warnings) across wave,
    00-run-status.json (both v0.3 and legacy v0.2 nested repository.head_commit),
    and backlog root. Never silently swallows corrupted JSON without recording a warning.
    """
    baseline = explicit_baseline
    preexisting_dirty: Set[str] = set()
    warnings: List[str] = []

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
            repo_meta = git_meta.get("repository", {}) or {}
            if not baseline:
                baseline = (
                    git_meta.get("baseline_commit")
                    or git_meta.get("head_commit")
                    or repo_meta.get("head_commit")
                    or None
                )
            for f in git_meta.get("baseline_dirty_files", []) or []:
                preexisting_dirty.add(str(f).replace("\\", "/"))
        except Exception as exc:
            warnings.append(f"Failed to parse {status_path.name}: {exc}")

    if not baseline:
        baseline = backlog.get("baseline_commit") or None

    return baseline, preexisting_dirty, warnings


def get_git_changed_files(
    workspace: Path,
    baseline_commit: Optional[str] = None,
    git_available: Optional[bool] = None,
    resolved_ref: Optional[str] = None,
) -> Tuple[bool, Set[str]]:
    """
    Return (git_available, changed_rel_paths) covering modified tracked files
    (vs baseline_commit or HEAD) plus untracked non-ignored files.
    """
    if git_available is None:
        git_available = is_git_repo(workspace)
    if not git_available:
        return False, set()

    changed: Set[str] = set()
    ref = resolved_ref if resolved_ref is not None else resolve_git_ref(workspace, baseline_commit)
    if ref:
        rc, out = run_git(workspace, ["diff", "--name-only", ref])
        if rc == 0:
            for line in out.splitlines():
                norm = normalize_rel_path(line)
                if norm:
                    changed.add(norm)
    else:
        rc, out = run_git(workspace, ["diff", "--cached", "--name-only"])
        if rc == 0:
            for line in out.splitlines():
                norm = normalize_rel_path(line)
                if norm:
                    changed.add(norm)

    rc_u, out_u = run_git(workspace, ["ls-files", "--others", "--exclude-standard"])
    if rc_u == 0:
        for line in out_u.splitlines():
            norm = normalize_rel_path(line)
            if norm:
                changed.add(norm)

    return True, changed


def batch_get_git_added_lines(
    workspace: Path,
    rel_paths: List[str],
    baseline_commit: Optional[str] = None,
    git_available: Optional[bool] = None,
    resolved_ref: Optional[str] = None,
) -> Dict[str, Optional[List[Tuple[int, str]]]]:
    """
    Batched git-diff added-lines extraction (2 git invocations total regardless of file count).

    For each rel_path:
      - Returns [(line_number, line_content), ...] if workspace is a git repo with a
        valid ref and the file is tracked by git (empty list means tracked & untouched).
      - Returns None if full-file scanning should be used (non-git workspace, no commit ref,
        or untracked new file).
    """
    normalized = [normalize_rel_path(p) for p in rel_paths]
    result: Dict[str, Optional[List[Tuple[int, str]]]] = {p: None for p in normalized}
    if not normalized:
        return result

    if git_available is None:
        git_available = is_git_repo(workspace)
    if not git_available:
        return result

    ref = resolved_ref if resolved_ref is not None else resolve_git_ref(workspace, baseline_commit)
    if not ref:
        return result

    # 1. Single batched `git ls-files` to identify which requested files are tracked
    rc_ls, out_ls = run_git(workspace, ["ls-files", "--", *normalized])
    if rc_ls != 0:
        return result

    tracked_set: Set[str] = {
        normalize_rel_path(line) for line in out_ls.splitlines() if line.strip()
    }
    tracked_requested = [p for p in normalized if p in tracked_set]
    if not tracked_requested:
        return result

    for p in tracked_requested:
        result[p] = []

    # 2. Single batched `git diff --unified=0` across all tracked requested files
    rc_diff, diff_out = run_git(
        workspace,
        ["diff", "--unified=0", "--no-color", "--no-ext-diff", ref, "--", *tracked_requested],
    )
    if rc_diff != 0:
        # Fallback to full-file scan on git diff error
        for p in tracked_requested:
            result[p] = None
        return result

    current_file: Optional[str] = None
    cur_line = 0
    for raw in diff_out.splitlines():
        if raw.startswith("diff --git "):
            current_file = None
            cur_line = 0
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target.startswith('"') and target.endswith('"'):
                target = target[1:-1]
            if target.startswith("b/"):
                target = target[2:]
            target = normalize_rel_path(target)
            if target in result and result[target] is not None:
                current_file = target
            else:
                current_file = None
            continue
        if raw.startswith("--- "):
            continue
        if current_file is None:
            continue
        m = HUNK_HEADER_RE.match(raw)
        if m:
            cur_line = int(m.group(1))
            continue
        if raw.startswith("+"):
            bucket = result[current_file]
            if bucket is not None:
                bucket.append((cur_line, raw[1:]))
            cur_line += 1

    return result
