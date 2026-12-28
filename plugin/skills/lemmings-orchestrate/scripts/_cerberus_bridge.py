#!/usr/bin/env python3
"""
Lemmings Squad — Optional Cerberus Three-Headed Gate Bridge (_cerberus_bridge.py)

Discovers a locally installed Cerberus skill (`~/.gemini/config/plugins/cerberus/skills/cerberus`
or `~/.gemini/config/skills/cerberus`), detects touched stacks and local governance docs
(Stratified Local Sovereignty), loads ONLY matching `references/*.md` checklists
(Progressive Disclosure), and builds an inlined prompt context for `lemming-bomber`.

Key Design Guarantees:
  1. Zero Hard Coupling: If Cerberus is not installed (or `cerberus_gate: "disabled"`),
     returns `active: False` so `lemming-bomber` falls back cleanly to its built-in audit.
  2. Cross-Workspace Safe: Reads Cerberus files in Python inside the orchestrator script
     instead of forcing subagents to follow symlinks outside the active workspace.
  3. Bounded Payload Size: Truncates individual reference blocks safely so prompts remain lean.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set

VALID_CERBERUS_MODES = {"auto", "enabled", "disabled"}

GOVERNANCE_FILENAMES = {
    "architecture.md",
    "gemini.md",
    "agents.md",
    "claude.md",
    "contributing.md",
    "security.md",
    "pyproject.toml",
    "tsconfig.json",
    "ruff.toml",
    ".golangci.yml",
    "analysis_options.yaml",
}

GOVERNANCE_DIRS = ("docs/adr", "docs/adrs", "docs/architecture", "adr", ".agents/rules")

LLM_DEPENDENCY_RE = re.compile(
    r"(openai|@google/genai|google-genai|google\.genai|anthropic|langchain|langgraph|"
    r"llamaindex|vercel/ai|@ai-sdk|modelcontextprotocol|vertexai|bedrock|prompt|system_prompt|tool_call)",
    re.IGNORECASE,
)

WEB_EXT_RE = re.compile(r"\.(ts|tsx|js|jsx|mjs|cjs|vue|svelte|py|go|java|kt|rs|rb|php|sql|html|css|scss)$", re.IGNORECASE)
MOBILE_EXT_RE = re.compile(r"(\.dart$|\.swift$|AndroidManifest\.xml|Info\.plist|\.pbxproj$|pubspec\.yaml)", re.IGNORECASE)
CLOUD_IAC_RE = re.compile(
    r"(Dockerfile|docker-compose|\.tf$|\.tfvars$|k8s|helm|Chart\.yaml|\.github/workflows|"
    r"gitlab-ci|cloudbuild|firestore\.rules|storage\.rules|wrangler\.(toml|jsonc?)|firebase\.json|iam|policy\.json)",
    re.IGNORECASE,
)
LLM_PATH_RE = re.compile(r"(prompt|agent|mcp|llm|rag|embedding|workflow|cerberus)", re.IGNORECASE)
DOC_ONLY_RE = re.compile(r"\.(md|txt|rst|adoc|png|jpg|jpeg|svg|gif|webp)$", re.IGNORECASE)


def discover_cerberus_skill_dir(explicit_path: Optional[str | Path] = None) -> Optional[Path]:
    """Locate Cerberus skill directory containing `SKILL.md`, or return None if not installed."""
    candidates: List[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    env_dir = os.environ.get("CERBERUS_SKILL_DIR")
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    home = Path.home()
    candidates.extend(
        [
            home / ".gemini" / "config" / "plugins" / "cerberus" / "skills" / "cerberus",
            home / ".gemini" / "config" / "skills" / "cerberus",
        ]
    )

    for cand in candidates:
        try:
            skill_md = cand / "SKILL.md"
            if skill_md.is_file():
                return cand.resolve()
        except Exception:
            continue
    return None


def resolve_cerberus_mode(workspace: Path, backlog: Optional[Dict[str, Any]] = None) -> str:
    """Resolve `cerberus_gate` policy ('auto' | 'enabled' | 'disabled') from backlog or workspace config."""
    if backlog:
        bg_cfg = backlog.get("config", {}) or {}
        val = str(bg_cfg.get("cerberus_gate", "")).strip().lower()
        if val in VALID_CERBERUS_MODES:
            return val

    cfg_path = workspace / ".lemmings" / "config.json"
    if cfg_path.is_file():
        try:
            ws_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            qa_cfg = ws_cfg.get("qa", {}) or {}
            val = str(qa_cfg.get("cerberus_gate", "")).strip().lower()
            if val in VALID_CERBERUS_MODES:
                return val
        except Exception:
            pass

    return "auto"


def discover_local_governance_docs(workspace: Path) -> List[str]:
    """Find local ADRs, ARCHITECTURE.md, GEMINI.md, SECURITY.md, etc. for Stratified Local Sovereignty."""
    found: List[str] = []
    try:
        for entry in sorted(workspace.iterdir()):
            if entry.is_file() and entry.name.lower() in GOVERNANCE_FILENAMES:
                found.append(entry.name)
    except Exception:
        pass

    for rel_dir in GOVERNANCE_DIRS:
        d = workspace / rel_dir
        if d.is_dir():
            try:
                for item in sorted(d.rglob("*")):
                    if item.is_file():
                        rel = str(item.relative_to(workspace)).replace("\\", "/")
                        found.append(rel)
                        if len(found) >= 30:
                            break
            except Exception:
                continue
    return sorted(set(found))


def detect_stacks_and_references(workspace: Path, touched_files: Set[str]) -> tuple[List[str], List[str]]:
    """
    Detect domain/tech stacks in scope and select ONLY matching Cerberus `references/*.md`
    (Progressive Disclosure).
    """
    stacks: Set[str] = set()
    refs: List[str] = []

    files_list = sorted(str(f).replace("\\", "/") for f in touched_files)
    has_executable_code = any(not DOC_ONLY_RE.search(f) for f in files_list) or not files_list

    # Web / Backend / API
    if (
        (workspace / "package.json").is_file()
        or (workspace / "pyproject.toml").is_file()
        or (workspace / "go.mod").is_file()
        or (workspace / "Cargo.toml").is_file()
        or any(WEB_EXT_RE.search(f) for f in files_list)
    ):
        stacks.add("web_api_backend")
        refs.append("security-web-api.md")

    # Mobile (Flutter / Android / iOS)
    if (
        (workspace / "pubspec.yaml").is_file()
        or (workspace / "android").is_dir()
        or (workspace / "ios").is_dir()
        or any(MOBILE_EXT_RE.search(f) for f in files_list)
    ):
        stacks.add("mobile")
        refs.append("security-mobile.md")

    # Cloud / Containers / IaC / CI/CD
    if (
        (workspace / "Dockerfile").is_file()
        or (workspace / "firebase.json").is_file()
        or (workspace / "firestore.rules").is_file()
        or (workspace / "wrangler.toml").is_file()
        or (workspace / "wrangler.jsonc").is_file()
        or any(CLOUD_IAC_RE.search(f) for f in files_list)
    ):
        stacks.add("cloud_iac")
        refs.append("security-cloud-iac.md")

    # LLM / AI Agents
    llm_manifest_hit = False
    for manifest_name in ("package.json", "pyproject.toml", "requirements.txt", "go.mod"):
        mp = workspace / manifest_name
        if mp.is_file():
            try:
                if LLM_DEPENDENCY_RE.search(mp.read_text(encoding="utf-8", errors="ignore")[:20000]):
                    llm_manifest_hit = True
                    break
            except Exception:
                pass
    if llm_manifest_hit or any(LLM_PATH_RE.search(f) for f in files_list):
        stacks.add("llm_ai")
        refs.append("security-llm-ai.md")

    # Always include Pillar 2 & Pillar 3 for executable code
    if has_executable_code:
        refs.append("performance-reliability.md")
        refs.append("maintainability-pragmatic-design.md")

    # Preserve deterministic order and deduplicate
    dedup_refs: List[str] = []
    for r in refs:
        if r not in dedup_refs:
            dedup_refs.append(r)

    return sorted(stacks), dedup_refs


def build_cerberus_context(
    workspace: Path,
    touched_files: Set[str],
    backlog: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    skill_dir_override: Optional[str | Path] = None,
    include_prompt_block: bool = True,
    max_ref_chars: int = 8000,
) -> Dict[str, Any]:
    """
    Resolve Cerberus integration state and optionally assemble an inlined,
    cross-workspace-safe Cerberus audit block for `lemming-bomber`.
    """
    mode = (mode_override or resolve_cerberus_mode(workspace, backlog)).strip().lower()
    if mode not in VALID_CERBERUS_MODES:
        mode = "auto"

    if mode == "disabled":
        return {
            "mode": mode,
            "installed": False,
            "active": False,
            "skill_dir": None,
            "detected_stacks": [],
            "governance_docs": [],
            "loaded_references": [],
            "prompt_block": "",
            "warning": None,
        }

    skill_dir = discover_cerberus_skill_dir(skill_dir_override)
    if skill_dir is None:
        warning = (
            "cerberus_gate='enabled' in config, but Cerberus skill was not found locally; "
            "falling back to standard Bomber OWASP/regression audit."
            if mode == "enabled"
            else None
        )
        return {
            "mode": mode,
            "installed": False,
            "active": False,
            "skill_dir": None,
            "detected_stacks": [],
            "governance_docs": [],
            "loaded_references": [],
            "prompt_block": "",
            "warning": warning,
        }

    stacks, selected_refs = detect_stacks_and_references(workspace, touched_files)
    governance_docs = discover_local_governance_docs(workspace)

    loaded_refs: List[str] = []
    ref_sections: List[str] = []
    refs_dir = skill_dir / "references"

    for ref_name in selected_refs:
        ref_path = refs_dir / ref_name
        if ref_path.is_file():
            loaded_refs.append(ref_name)
            if include_prompt_block:
                try:
                    content = ref_path.read_text(encoding="utf-8", errors="replace").strip()
                    if len(content) > max_ref_chars:
                        content = content[:max_ref_chars] + "\n... (truncated)"
                    ref_sections.append(f"### Cerberus Reference: `{ref_name}`\n{content}")
                except Exception:
                    continue

    prompt_block = ""
    if include_prompt_block:
        gov_str = ", ".join(f"`{g}`" for g in governance_docs) if governance_docs else "(none found)"
        prompt_block = "\n\n".join(
            [
                "## CERBERUS THREE-HEADED GATE PROTOCOL (ACTIVE)",
                (
                    "Audit the changes across Cerberus's 3 pillars — **1. Security (AppSec)**, "
                    "**2. Performance & Reliability**, and **3. Maintainability, Architecture & Pragmatic Design** — "
                    "following **Evidence or Silence** (`file:line`, concrete code evidence, realistic failure/exploit "
                    "scenario, and minimal fix) and **Stratified Local Sovereignty** (honor local governance docs: "
                    f"{gov_str}; never downgrade exploitable Critical/High Security bugs without an explicit waiver)."
                ),
                (
                    "**Verdict-to-Lemmings State Mapping (MANDATORY):**\n"
                    "- `BLOCKED` (>= 1 **Blocker** finding or failing deterministic checks) -> set Bomber `verdict: \"FAILED\"`, "
                    "`cerberus_verdict: \"BLOCKED\"`, and populate `failed_task_ids` (in Fused Final Gate) or `hotfix_tasks` "
                    "directly from each Blocker's `file:line` and suggested fix.\n"
                    "- `APPROVED_WITH_WARNINGS` (0 **Blockers**, >= 1 **Warning**) -> set Bomber `verdict: \"PASSED\"`, "
                    "`cerberus_verdict: \"APPROVED_WITH_WARNINGS\"`, and list every Warning concisely in `cerberus_warnings` "
                    "so they appear in `06-bomber-*.md` and `08-final-summary.md` without blocking delivery.\n"
                    "- `APPROVED` (0 **Blockers**, 0 **Warnings**) -> set Bomber `verdict: \"PASSED\"`, "
                    "`cerberus_verdict: \"APPROVED\"`, `cerberus_warnings: []`.\n"
                    "- **Hard Rule:** Pure style, naming, Clean Code, or DRY/YAGNI refactors are NEVER Blockers."
                ),
                *ref_sections,
            ]
        )

    return {
        "mode": mode,
        "installed": True,
        "active": True,
        "skill_dir": str(skill_dir),
        "detected_stacks": stacks,
        "governance_docs": governance_docs,
        "loaded_references": loaded_refs,
        "prompt_block": prompt_block,
        "warning": None,
    }
