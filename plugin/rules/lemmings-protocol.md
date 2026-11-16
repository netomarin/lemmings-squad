---
trigger: model_decision
description: "Use these rules whenever the user mentions Lemmings, Commander, approves a plan ('aprovado', 'pode seguir', 'continue'), requests a feature/change/bugfix, or works in a repository containing a .lemmings/ directory."
---

# Lemmings Squad — Zero-Friction UX, Adaptive Triage (Stage 0), File Ownership & State Machine Protocol

1. **Zero Technical Boilerplate for the User:**
   - The user must NEVER be asked or expected to know internal script names (`state_manager.py`), internal step prefixes (`00-`..`08-`), or CLI flags.
   - Simple natural commands from the user such as *"Quero alterar a regra X"*, *"Corrija o bug Y"*, *"Rode o Lemmings nessa spec"*, *"Aprovado"*, *"Pode seguir"*, or *"Continue o Lemmings"* are sufficient to trigger and advance the entire workflow.
2. **Stage 0 — Adaptive Complexity Triage & Spec-Optional Intake (`lemmings-intake`):**
   - A pre-written specification file is **NOT required**. Whenever the user asks for a code change, bugfix, refactoring, or feature without a spec file, first perform a **Quick Codebase Pre-Check** (never ask the user what can be answered by reading the code) and classify complexity into one of 3 modes:
     - **`DIRECT` (Antigravity Native Flow — Bypass Lemmings):** If the change is trivial/localized (1–2 files, clear scope, low risk, no need for multi-agent waves), state in 1 concise line why Lemmings is bypassed, identify the minimum necessary changes + verification test, and execute directly in Antigravity's standard flow without creating `.lemmings/runs/`.
     - **`FAST_TRACK` (Streamlined 1-Wave Lemmings):** If the change is a contained bugfix or small feature (2–4 files in one module, 1 Wave) that benefits from Zero-Trust Builder + Inspector validation, clarify any open detail via `ask_question`, synthesize `.lemmings/runs/<run-id>/00-request-spec.md`, skip a separate `lemming-scout` subagent, and generate `02-implementation-plan.md` (`--mode fast_track`).
     - **`FULL_SQUAD` (Full Multi-Wave Lemmings):** If the request involves multiple layers/modules, DDD bounded contexts, or architectural changes, conduct a **Grill-Me Interview** (`lemmings-intake`: walk the decision tree, always provide a `(Recommended)` option first), synthesize `.lemmings/runs/<run-id>/00-request-spec.md`, and run the complete Stage 1 $\rightarrow$ Stage 6 pipeline (`--mode full`).
3. **Automatic State Detection & Skill Reload:**
   - Whenever the user approves a plan or asks to continue a run, ALWAYS read the latest `lemmings-orchestrate` skill (`SKILL.md`) first, check `<workspace_root>/.lemmings/runs/` for the active `<run-id>`, inspect `00-run-status.json`, and automatically execute the next stage of the state machine.
4. **File-First Output Standard (for `FAST_TRACK` and `FULL_SQUAD` runs):**
   - Every stage and subagent in a Lemmings run must write its standardized files inside `<workspace_root>/.lemmings/runs/<run-id>/` (`00-run-status.json`, optional `00-request-spec.md`, `01-scout-report.md`, `02-implementation-plan.md`, `03-backlog.json`, `03-backlog.md`, `04-wave-<W>-builder-<TASK-ID>.md`, etc.) automatically behind the scenes.
5. **Strict Parallel File Ownership (`target_files` & `test_files`):**
   - Each `lemming-builder` subagent may ONLY create or edit files listed in its assigned task's `target_files` and `test_files`, plus its own `04-wave-<W>-builder-<TASK-ID>.md` report.
   - Subagents must NEVER directly overwrite `03-backlog.json` or `00-run-status.json` using file-edit tools during parallel waves; all task status updates must go through `state_manager.py update-task` (which uses `fcntl.flock` atomic locking).
6. **Status Governance (`DEV_DONE` vs `VERIFIED`):**
   - `lemming-builder` may only set task status to `IN_PROGRESS` or `DEV_DONE`.
   - Only `lemming-inspector` (or the Commander Wave Gate during Stage 3 testing) may transition a task from `DEV_DONE` to `VERIFIED`.
