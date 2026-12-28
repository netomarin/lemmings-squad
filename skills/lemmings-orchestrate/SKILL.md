---
name: lemmings-orchestrate
description: >-
  Orchestrate the Lemmings Squad multi-agent software development lifecycle.
  Use this skill whenever the user explicitly asks to run Lemmings Squad, invoke
  lemming-commander, approves an active implementation plan, or asks to resume an
  active run in .lemmings/runs/.
---

# Lemmings Squad — Orchestration Skill (`lemmings-orchestrate`)

Use this skill to execute or resume the **Lemmings Squad** workflow in the active workspace.
Always communicate with the user and write human-facing plans/summaries in the **language of the user's prompt**, handling all file prefixes (`00`..`08`) and scripts automatically behind the scenes.

> **Portable Script Paths:** Resolve `<scripts_dir>` from this `SKILL.md` file's sibling [`./scripts/`](./scripts/) directory (`state_manager.py`, `verify_wave.py`, `run_bomber_checks.py`, `check_deploy_readiness.py`, `lemmings_workflow.py`, `dashboard_server.py`). Never hardcode `~/.gemini/config/plugins/lemmings-squad/`. Use `python3` on macOS/Linux or `python` on Windows.

---

## Automatic State Machine & Resume Detection (Check First)

Check `<workspace_root>/.lemmings/runs/` for an active run and inspect its `00-run-status.json`:

| `current_step` in `00-run-status.json` | Trigger | Automatic Action |
| :--- | :--- | :--- |
| *(No active run — conversational request)* | User asks Lemmings for a feature/change/bugfix without a spec file | Run **Stage 0 (`lemmings-intake`)**: Codebase Pre-Check $\rightarrow$ Triage (`DIRECT` / `FAST_TRACK` / `FULL_SQUAD`) $\rightarrow$ Grill-Me interview if needed $\rightarrow$ `00-request-spec.md` $\rightarrow$ Stage 1. |
| *(No active run — spec file provided)* | User gives a spec file path | Run **Stage 1**: `init-run` $\rightarrow$ `lemming-scout` (`Model: "flash"`) $\rightarrow$ `02-implementation-plan.md` $\rightarrow$ Human Approval Gate. |
| `02_FAST_TRACK_PLANNING` | Fast-Track run initialized | Write concise `02-implementation-plan.md` from Stage 0 findings (skip `lemming-scout`) and request approval. |
| `02_WAITING_PLAN_APPROVAL` / `02_PLAN_APPROVED` | User approves plan ("Approved", "Proceed", "Continue") | Mark plan `APPROVED`, run **Stage 2** (`03-backlog.json` + `validate-backlog`), and launch **Stages 3–6** via `run_workflow` (`lemmings_workflow.py`). |
| `03_BACKLOG_READY` / `04_WAVE_*` / `05_*` / `06_*` / `07_*` | User asks to resume/continue | Resume automatically from the recorded state via `lemmings_workflow.py` (or fallback subagent loop). |

---

## Stage 1: Discovery, Planning & Human Approval Gate (`00`, `01`, `02`)

1. **Initialize Run (`00-run-status.json`):**
   ```bash
   python3 "<scripts_dir>/state_manager.py" init-run \
     --workspace "<workspace_root>" \
     --run-id "<YYYYMMDD>-<slug>" \
     --mode "<full|fast_track>" \
     --spec "<relative_spec_path_or_00-request-spec.md>"
   ```
2. **Reconnaissance (`full` vs `fast_track`):**
   - If `execution_mode == "full"`: invoke `lemming-scout` (`Workspace: "inherit"`, `Model: "flash"`) to read the spec + referenced docs and write `<workspace_root>/.lemmings/runs/<run-id>/01-scout-report.md`.
   - If `execution_mode == "fast_track"`: skip `lemming-scout` and use Stage 0 findings directly.
3. **Write Plan & Request Human Approval:**
   - Write `<workspace_root>/.lemmings/runs/<run-id>/02-implementation-plan.md` (in the user's language) and update `00-run-status.json` to `"current_step": "02_WAITING_PLAN_APPROVAL"`, `"status": "WAITING_APPROVAL"`.
   - Present concise links and call `ask_question` (unless `auto_approve: true`) with:
     - `(Recommended) Approve the plan and start execution`
     - `Request adjustments before approving`
     - `Pause for now`
   - Record requested plan revisions via `state_manager.py record-interaction --type plan_revision`.

---

## Stage 2: Backlog DAG Validation (`03-backlog.json` & `03-backlog.md`)

1. Write `<workspace_root>/.lemmings/runs/<run-id>/03-backlog.json` (conforming to [`./resources/schemas/backlog.schema.json`](./resources/schemas/backlog.schema.json)).
2. Validate DAG dependencies, cycle safety, and auto-partition any same-wave file collisions into sequential collision-free waves:
   ```bash
   python3 "<scripts_dir>/state_manager.py" validate-backlog \
     --run-dir "<workspace_root>/.lemmings/runs/<run-id>"
   ```

---

## Stages 3–6: High-Performance Post-Approval Execution

### Preferred Path — Deterministic Python `run_workflow` (`lemmings_workflow.py`)
Invoke Antigravity's `run_workflow` tool so the mechanical DAG loop runs directly in Python with zero Commander LLM turn overhead:
- **`ScriptPath`:** `<scripts_dir>/lemmings_workflow.py`
- **`Args`:** `{"workspace": "<workspace_root>", "run_id": "<run-id>"}`
- **`Description`:** `"Execute Lemmings Squad DAG pipeline for <run-id>"`

`lemmings_workflow.py` automatically orchestrates:
1. **DAG Ready-Queue Scheduling** (`state_manager.py next-ready-tasks`) — eliminates Wave Barrier stalls.
2. **Model Tiering** (`flash` on Builder attempt 1 $\rightarrow$ `pro` on retry/high-complexity; `pro` for Inspector/Bomber; `flash` for Floater).
3. **Compact JSON Reports** (`finish` schemas persisted via `update-task --summary-json`).
4. **Fused Final Gate** (merges `Inspector` + `Bomber` on `fast_track`, single-wave, or final remaining batch, with deadlock-free `--fail-tasks` retry escalation).
5. **Optional Cerberus Three-Headed Gate** (`run_bomber_checks.py --include-cerberus-context`, auto-enabled when Cerberus is installed locally with graceful fallback otherwise).
6. **Deterministic Floater Short-Circuit** (`state_manager.py evaluate-deploy` skips spawning `lemming-floater` in milliseconds when deploy is disabled/`none`).
7. **Consolidated Summary (`08-final-summary.md`)** via `state_manager.py finalize-run`.

### Fallback Path — Manual Subagent Loop (when `run_workflow` is unavailable)
1. **Build Batch:** Run `python3 "<scripts_dir>/state_manager.py" next-ready-tasks --run-dir "<run_dir>"`. When `"status": "TASKS_READY"`, launch all `executable_tasks` concurrently via `invoke_subagent` (`TypeName: "lemming-builder"`, `Workspace: "inherit"`, `Model: task["recommended_model"]`), passing `<scripts_dir>`.
2. **Audit (`INSPECTION_READY`):**
   - If `"can_use_fused_final_gate": true`: skip separate `lemming-inspector` and invoke `lemming-bomber` (`Model: "pro"`) in Fused Final Gate mode.
   - Otherwise: invoke `lemming-inspector` (`Model: "pro"`) to run `verify_wave.py --task-ids ...` and update tasks, then loop back to Step 1.
3. **Global QA & Security (`ALL_TASKS_VERIFIED` or Fused Final Gate):** Invoke `lemming-bomber` (`Model: "pro"`) running `run_bomber_checks.py --include-cerberus-context`, write `06-bomber-qa-security-attempt-<A>.md`, and call `record-qa` (with `--verify-tasks`/`--fail-tasks` and `--cerberus-verdict`/`--warnings-json`). Handle `RETRY_FAILED_TASKS` or `CREATE_HOTFIX_WAVE` automatically; halt on `CIRCUIT_BREAKER`.
4. **Deploy Short-Circuit & Finalize:** Run `python3 "<scripts_dir>/state_manager.py" evaluate-deploy --workspace "<workspace_root>" --run-dir "<run_dir>"`. Invoke `lemming-floater` (`Model: "flash"`) **only** when `"should_invoke_floater": true`. Finally run `state_manager.py finalize-run --overwrite-summary` and present clickable `file://` links to `08-final-summary.md`, `06-bomber-*.md`, `03-backlog.md`, and `00-run-status.json`.
