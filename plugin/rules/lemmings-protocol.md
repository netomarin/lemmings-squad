---
trigger: model_decision
description: "Use these rules whenever the user mentions Lemmings, Commander, approves a plan ('aprovado', 'pode seguir', 'continue'), requests a feature/change/bugfix, or works in a repository containing a .lemmings/ directory."
---

# Lemmings Squad — Zero-Friction UX, Adaptive Triage (Stage 0), DAG Scheduling & Zero-Trust Protocol (v0.3)

1. **Zero Technical Boilerplate for the User:**
   - The user must NEVER be asked or expected to know internal script names (`state_manager.py`, `lemmings_workflow.py`), internal step prefixes (`00-`..`08-`), or CLI flags.
   - Simple natural commands from the user such as *"Quero alterar a regra X"*, *"Corrija o bug Y"*, *"Rode o Lemmings nessa spec"*, *"Aprovado"*, *"Pode seguir"*, or *"Continue o Lemmings"* are sufficient to trigger and advance the entire workflow.
2. **Stage 0 — Adaptive Complexity Triage & Spec-Optional Intake (`lemmings-intake`):**
   - A pre-written specification file is **NOT required**. Whenever the user asks for a code change, bugfix, refactoring, or feature without a spec file, first perform a **Quick Codebase Pre-Check** (never ask the user what can be answered by reading the code) and classify complexity into one of 3 modes:
     - **`DIRECT` (Antigravity Native Flow — Bypass Lemmings):** If the change is localized/low-risk ($\le 3$ files, $\le 100$ lines of straightforward logic, clear scope, no cross-module contract or schema change), state in 1 concise line why Lemmings is bypassed, identify the minimum necessary changes + verification test, execute directly in Antigravity's standard flow without creating `.lemmings/runs/`, and log completion via `state_manager.py record-direct`.
     - **`FAST_TRACK` (Streamlined 1-Wave Lemmings with Fused Final Gate):** If the change is a contained bugfix or small-to-medium feature (2–5 files in one module, 1 Wave) that benefits from Zero-Trust validation, clarify open details via `ask_question`, synthesize `.lemmings/runs/<run-id>/00-request-spec.md`, skip `lemming-scout`, generate `02-implementation-plan.md` (`--mode fast_track`), and execute Builders $\rightarrow$ **Fused Final Gate** (merged `Inspector` + `Bomber`).
     - **`FULL_SQUAD` (Full DAG Lemmings via `run_workflow`):** If the request involves multiple layers/modules, DDD bounded contexts, security-critical logic, or architectural changes, conduct a **Grill-Me Interview** (`lemmings-intake`: walk the decision tree, always provide a `(Recommended)` option first), synthesize `.lemmings/runs/<run-id>/00-request-spec.md`, dispatch `lemming-scout` (`Model: "flash"`), and after plan approval run the DAG Ready-Queue + Model Tiering pipeline (`lemmings_workflow.py`).
3. **Automatic State Detection & Skill Reload:**
   - Whenever the user approves a plan or asks to continue a run, ALWAYS read the latest `lemmings-orchestrate` skill (`SKILL.md`) first, check `<workspace_root>/.lemmings/runs/` for the active `<run-id>`, inspect `00-run-status.json`, and automatically execute the next stage of the state machine.
4. **Compact File-First Output Standard (for `FAST_TRACK` and `FULL_SQUAD` runs):**
   - Persist run state and human-facing artifacts inside `<workspace_root>/.lemmings/runs/<run-id>/` (`00-run-status.json`, optional `00-request-spec.md`, `01-scout-report.md`, `02-implementation-plan.md`, `03-backlog.json`, `03-backlog.md`, `06-bomber-*.md`, `08-final-summary.md`).
   - By default (`compact_reports: true`), intermediate Builder and Inspector results are persisted as concise structured JSON inside `03-backlog.json` (`update-task --summary-json`) rather than verbose intermediate Markdown files (`04-*.md`/`05-*.md`).
5. **Strict Parallel File Ownership (`target_files` & `test_files` — Enforced via `git diff`):**
   - `state_manager.py validate-backlog` **auto-partitions** same-wave file collisions into sequential waves so parallel builders never share files or require risky worktree merges.
   - Each `lemming-builder` subagent may ONLY create or edit files listed in its assigned task's `target_files` and `test_files`. `verify_wave.py` enforces this deterministically against `git diff` and flags out-of-scope edits as `ownership_violations`.
   - Subagents must NEVER directly overwrite `03-backlog.json` or `00-run-status.json`; all task status updates must go through `state_manager.py` (which uses `fcntl.flock` atomic locking).
6. **Status Governance (`DEV_DONE` vs `VERIFIED`), Model Tiering & Short-Circuits:**
   - `lemming-builder` may only set task status to `IN_PROGRESS` or `DEV_DONE` (runs on `flash` on attempt 1, auto-escalating to `pro` on retry or high-complexity tasks).
   - Only `lemming-inspector` or `lemming-bomber` (in Fused Final Gate mode via `record-qa --verify-tasks`) may transition a task from `DEV_DONE` to `VERIFIED` (both run on `pro`).
   - Always run `state_manager.py evaluate-deploy` before invoking `lemming-floater` so non-deploy runs short-circuit deterministically in milliseconds.
