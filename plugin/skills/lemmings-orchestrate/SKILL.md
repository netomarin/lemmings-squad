---
name: lemmings-orchestrate
description: >-
  Orchestrate the Lemmings Squad multi-agent software development lifecycle.
  Use this skill whenever the user asks to run Lemmings, invoke the Commander/Tech-Lead,
  approves an implementation plan ("aprovado", "pode seguir", "continuar"), or requests
  a feature, change, bugfix, or refactoring (with or without a pre-existing specification file).
---

# Lemmings Squad — Orchestration Skill (`lemmings-orchestrate`)

Use this skill to execute or resume the **Lemmings Squad** workflow in the active workspace.
**IMPORTANT UX RULE:** The user only interacts using natural phrases (e.g., *"Quero alterar X"*, *"Corrija o bug Y"*, *"Use o Lemmings na spec X"*, *"Aprovado"*, *"Pode continuar"*). You must handle all file naming (`00`..`08`) and helper script calls (`state_manager.py`, `verify_wave.py`, `run_bomber_checks.py`) **automatically behind the scenes** without ever requiring the user to mention them.

---

## Automatic State Machine & Resume Detection (Check This First!)

Whenever invoked, first check if `<workspace_root>/.lemmings/runs/` already has an active run directory. Read its `00-run-status.json` to decide which stage to execute automatically:

| `current_step` in `00-run-status.json` | User Intent / Trigger | Action to Execute Automatically |
| :--- | :--- | :--- |
| *(No active run yet — Conversational Request without Spec)* | User asks for a change, bugfix, refactoring, or feature without a spec file | Run **Stage 0 (`lemmings-intake`)**: Perform Quick Codebase Pre-Check $\rightarrow$ Triage (`DIRECT` vs `FAST_TRACK` vs `FULL_SQUAD`). If `DIRECT`, bypass Lemmings and execute directly in Antigravity. Otherwise, conduct **Grill-Me Interview** (if needed), write `.lemmings/runs/<run-id>/00-request-spec.md`, and proceed to **Stage 1**. |
| *(No active run yet — Spec File Provided)* | User gives an existing spec file path | Run **Stage 1** (`Step 1` $\rightarrow$ `Step 4`): Create `00-run-status.json`, dispatch `lemming-scout` (`01-scout-report.md`), write `02-implementation-plan.md`, and ask for approval. |
| `02_FAST_TRACK_PLANNING` | Fast-Track run initialized after Stage 0 | Write concise `02-implementation-plan.md` directly from Stage 0 findings (skipping separate `lemming-scout`), update status to `02_WAITING_PLAN_APPROVAL`, and ask for approval. |
| `02_WAITING_PLAN_APPROVAL` or `02_PLAN_APPROVED` | User says *"Aprovado"*, *"Pode seguir"*, *"Continue"*, or clicks Approve | Mark `02-implementation-plan.md` as `APPROVED`, run **Stage 2** (`Step 5` $\rightarrow$ `Step 6`: generate `03-backlog.json` & `03-backlog.md`), and immediately continue into **Stages 3, 4, 5 & 6** (`Step 7` $\rightarrow$ `Step 13`). |
| `03_BACKLOG_READY` or `04_WAVE_*` | User says *"Pode seguir"*, *"Continue"*, *"Executar"* | Run **Stages 3 & 4** (`Step 7` $\rightarrow$ `Step 9`) across all waves until `ALL_WAVES_VERIFIED`, then automatically run **Stages 5 & 6** (`Step 10` $\rightarrow$ `Step 13`). |
| `05_ALL_WAVES_VERIFIED` or `06_QA_FAILED_*` | User says *"Pode seguir"*, *"Continue"*, *"Rodar QA"* | Run **Stage 5** (`Step 10` $\rightarrow$ `Step 11`): Dispatch `lemming-bomber` (`06-bomber-qa-security-attempt-<A>.md`) with Hotfix Wave auto-healing if needed, then proceed to **Stage 6** (`Step 12` $\rightarrow$ `Step 13`). |
| `06_QA_SECURITY_PASSED` or `07_DEPLOY_*` | User says *"Pode seguir"*, *"Continue"*, *"Deploy"*, *"Finalizar"* | Run **Stage 6** (`Step 12` $\rightarrow$ `Step 13`): Dispatch `lemming-floater` (`07-floater-deploy-<env>.md`) and finalize the run (`08-final-summary.md`). |

---

## Stage 0: Adaptive Complexity Triage, Grill-Me Interview & Spec Synthesis (`lemmings-intake`)

When the user asks for an alteration, bugfix, refactoring, or feature **without** providing a ready-made specification file (or when you need to evaluate if Lemmings is even needed):

1. **Quick Codebase Pre-Check ("Codebase First, Questions Second"):**
   - Inspect the relevant files/modules first (1–3 read/search tool calls).
   - **Never ask the user what can be answered by reading the code.**
2. **Triage Execution Tier (`DIRECT` vs `FAST_TRACK` vs `FULL_SQUAD`):**
   - **`DIRECT` (Bypass Lemmings — Antigravity Native Flow):**
     - If the change is localized and low-risk ($\le 3$ files, $\le 100$ lines of straightforward logic, clear scope, zero cross-module contract change), **do NOT initialize a Lemmings run**.
     - Tell the user in 1 concise sentence why Lemmings is bypassed and what minimum action + verification test you will perform, execute it directly in Antigravity's standard flow, and log `state_manager.py record-direct`.
   - **`FAST_TRACK` (Streamlined 1-Wave Lemmings + Fused Final Gate — `--mode fast_track`):**
     - For contained bugfixes or small-to-medium features (2–5 files in a single module, 1 Wave) that benefit from Zero-Trust validation without spawning `lemming-scout` or duplicating Inspector + Bomber test runs.
   - **`FULL_SQUAD` (Full DAG Lemmings via `run_workflow` — `--mode full`):**
     - For multi-layer features (DDD), multi-module refactorings, security-critical workflows, or complex specs.
3. **Grill-Me Requirement Interview (When Decisions or Edge Cases Are Open):**
   - Walk down the open branches of the decision tree with the user before writing the plan.
   - Always provide a `(Recommended)` option first in `ask_question`, grounded in what you found in the codebase.
   - Use a single batched `ask_question` call when there are only 1–3 objective questions, or iterative one-by-one Grill-Me questioning when exploring an open-ended architectural design.
4. **Synthesize `00-request-spec.md`:**
   - Once requirements and acceptance criteria are confirmed, initialize the run (`state_manager.py init-run --mode <full|fast_track>`) and write `<workspace_root>/.lemmings/runs/<run-id>/00-request-spec.md` (following `templates/00-request-spec.template.md`).
   - *(Optional: if it is a major new domain feature and the project maintains `docs/specs/`, you may also save/reference it in `docs/specs/`).*

---

## MANDATORY RULE: File-First Output Standard (For `FAST_TRACK` and `FULL_SQUAD` Runs)

**NEVER return Lemmings run outputs only on the chat screen or only inside internal brain artifacts.**
Every step and subagent in a Lemmings run MUST persist its output as physical, step-numbered files inside `<workspace_root>/.lemmings/runs/<run-id>/`:

| Step Prefix | File Name Pattern in `.lemmings/runs/<run-id>/` | Producer | Cardinality |
| :--- | :--- | :--- | :--- |
| **`00`** | `00-run-status.json` & *(optional)* `00-request-spec.md` | `lemming-commander` / `state_manager.py` | 1 per run |
| **`01`** | `01-scout-report.md` *(or `01-scout-report-<scope>.md`)* | `lemming-scout` | $1..N$ per `full` run *(skipped in `fast_track`)* |
| **`02`** | `02-implementation-plan.md` | `lemming-commander` | 1 per run |
| **`03`** | `03-backlog.json` & `03-backlog.md` | `lemming-commander` + `state_manager.py` | 1 pair per run |
| **`04`** | `04-wave-<W>-builder-<TASK_ID>.md` | `lemming-builder` | 1 per task/wave |
| **`05`** | `05-wave-<W>-inspector-attempt-<A>.md` | `lemming-inspector` | 1 per wave validation attempt |
| **`06`** | `06-bomber-qa-security-attempt-<A>.md` | `lemming-bomber` | $1..N$ per run |
| **`07`** | `07-floater-deploy-<env>.md` | `lemming-floater` | 1 per run |
| **`08`** | `08-final-summary.md` | `lemming-commander` + `state_manager.py` | 1 per run |

---

## Stage 1: Discovery, Planning & Approval (`00`, `01`, `02`)

### Step 1: Initialize Run Directory & Write `00-run-status.json`
1. Determine the active workspace root directory (`<workspace_root>`).
2. Generate `<run-id>` in the format `<YYYYMMDD>-<slug>` (e.g., `20260930-auth-refactor`).
3. Run `state_manager.py init-run` via `run_command` (`--spec` is optional and defaults to `.lemmings/runs/<run-id>/00-request-spec.md`):
   ```bash
   python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py init-run \
     --workspace "<workspace_root>" \
     --run-id "<run-id>" \
     --mode "<full|fast_track>" \
     --spec "<relative_path_to_spec_or_00-request-spec.md>"
   ```

### Step 2: Reconnaissance (`FULL_SQUAD` vs `FAST_TRACK`)
- **If `execution_mode == "full"`:**
  1. Call `invoke_subagent` with `TypeName: "lemming-scout"`, `Workspace: "inherit"`, and `Model: "flash"` (Model Tiering: fast reconnaissance).
     - Explicitly instruct `lemming-scout` to read `spec_source` (either the user's spec file or `.lemmings/runs/<run-id>/00-request-spec.md`) and write `<workspace_root>/.lemmings/runs/<run-id>/01-scout-report.md` using `write_to_file` before finishing.
  2. Wait for `lemming-scout` to finish and verify via `view_file` that `<workspace_root>/.lemmings/runs/<run-id>/01-scout-report*.md` exists on disk.
- **If `execution_mode == "fast_track"`:**
  - Skip spawning a separate `lemming-scout` subagent (use the Stage 0 Codebase Pre-Check findings directly) and proceed immediately to **Step 3**.

### Step 3: Write `02-implementation-plan.md` & Update `00-run-status.json`
1. Read `<workspace_root>/.lemmings/runs/<run-id>/01-scout-report*.md` (or `.lemmings/runs/<run-id>/00-request-spec.md` in `fast_track` mode).
2. Call `write_to_file` (`Overwrite: true`) to create `<workspace_root>/.lemmings/runs/<run-id>/02-implementation-plan.md`.
3. Update `<workspace_root>/.lemmings/runs/<run-id>/00-run-status.json` setting `"current_step": "02_WAITING_PLAN_APPROVAL"` and `"status": "WAITING_APPROVAL"`.

### Step 4: Request Plan Approval (Human Gate)
1. Show a concise summary with clickable `file://` links to `00-run-status.json`, `00-request-spec.md` (if synthesized), `01-scout-report.md` (if generated), and `02-implementation-plan.md`.
2. Unless `auto_approve: true` was set, call `ask_question`:
   - `(Recommended) Aprovar o plano e iniciar a execução`
   - `Solicitar ajustes no plano antes de aprovar`
   - `Pausar por enquanto`
3. If the user selects `Solicitar ajustes no plano antes de aprovar` (or asks for changes to the plan), record the revision via `state_manager.py record-interaction --run-dir "<workspace_root>/.lemmings/runs/<run-id>" --type plan_revision --reason "<ajuste solicitado>"`, update `02-implementation-plan.md`, and re-confirm.
4. As soon as the user approves, update `status: "APPROVED"` in `02-implementation-plan.md` and **automatically execute Stage 2, Stage 3, Stage 4, Stage 5, and Stage 6**.

---

## Stage 2: Backlog DAG, Waves & Planned Tests (`03-backlog.json` & `03-backlog.md`)

### Step 5: Write `<workspace_root>/.lemmings/runs/<run-id>/03-backlog.json`
Call `write_to_file` (`Overwrite: true`) to create `<workspace_root>/.lemmings/runs/<run-id>/03-backlog.json` containing `run_id`, `step: "03-backlog"`, `spec_path`, `plan_path`, `execution_mode`, `status: "READY"`, `config`, and `waves[]`.

### Step 6: Validate Backlog DAG (Auto-Partition Collisions) & Auto-Render `03-backlog.md`
Automatically run `state_manager.py validate-backlog` via `run_command`:
```bash
python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py validate-backlog \
  --run-dir "<workspace_root>/.lemmings/runs/<run-id>"
```
By default (`--collision-policy auto_partition`), any same-wave `target_files`/`test_files` overlap is automatically split into sequential collision-free waves (`isolation_mode: "inherit"`), eliminating risky worktree merges. Use `--strict-no-collisions` to fail validation on overlaps.

---

## Stages 3, 4, 5 & 6: High-Performance Execution (`run_workflow` Preferred)

### Preferred Path — Deterministic Python `run_workflow` (`lemmings_workflow.py`)
After `validate-backlog` succeeds, invoke Antigravity's `run_workflow` tool to run the entire post-approval lifecycle deterministically in Python without spending Commander LLM turns on mechanical DAG polling:
- **`ScriptPath`:** `~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/lemmings_workflow.py`
- **`Args`:** `{"workspace": "<workspace_root>", "run_id": "<run-id>"}`
- **`Description`:** `"Execute Lemmings Squad DAG pipeline for <run-id>"`

`lemmings_workflow.py` automatically runs:
1. **DAG Ready-Queue Scheduling (`state_manager.py next-ready-tasks`)** — eliminates Wave Barrier straggler latency.
2. **Model Tiering** (`flash` on Builder attempt 1 $\rightarrow$ `pro` on retry/high-complexity; `pro` for Inspector/Bomber; `flash` for Floater).
3. **Compact JSON Reports** (`finish` JSON schemas persisted via `update-task --summary-json`, eliminating verbose `04-*.md`/`05-*.md` latency).
4. **Fused Final Gate** (merges `Inspector` + `Bomber` on `fast_track`, single-wave, or final remaining batch).
5. **Deterministic Floater Short-Circuit** (`evaluate-deploy` skips spawning `lemming-floater` in 10ms when deploy is disabled/`none`).
6. **Final Consolidated Summary (`08-final-summary.md`)** via `finalize-run`.

---

### Fallback Path — Manual Subagent Loop (when `run_workflow` is unavailable)

### Step 7: Query DAG Ready-Queue & Dispatch Parallel `lemming-builder` Subagents
1. Run `state_manager.py next-ready-tasks`:
   ```bash
   python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py next-ready-tasks \
     --run-dir "<workspace_root>/.lemmings/runs/<run-id>"
   ```
2. If `"status": "TASKS_READY"`:
   - Launch **ALL tasks in `executable_tasks` concurrently** via `invoke_subagent` (`TypeName: "lemming-builder"`, `Workspace: "inherit"`, `Model: task["recommended_model"]`).
   - Builders persist concise JSON summaries via `state_manager.py update-task --status DEV_DONE --summary-json '...'`.

### Step 8: Zero-Trust Audit (`lemming-inspector` OR Fused Final Gate)
When `"status": "INSPECTION_READY"`:
- **If `"can_use_fused_final_gate": true`:** Skip spawning a separate `lemming-inspector` and go straight to **Step 10** (`lemming-bomber` in Fused Final Gate mode, passing `--verify-tasks` to `record-qa`).
- **Otherwise:** Invoke `lemming-inspector` (`TypeName: "lemming-inspector"`, `Workspace: "inherit"`, `Model: "pro"`) to run `verify_wave.py --task-ids ...` (parallel test execution + real `git diff` file ownership enforcement), inspect code/wiring/tests, and call `state_manager.py update-task`. Then loop back to **Step 7**.

### Step 9: Evaluate Circuit Breaker
- If `next-ready-tasks` returns `"status": "HALTED"`, stop execution and notify the user.

---

## Stage 5: Full Repository QA, Security Vulnerability Scan & Auto-Healing (`lemming-bomber`)

When all tasks are `VERIFIED` (or `can_use_fused_final_gate: true`):

### Step 10: Dispatch `lemming-bomber` (`06-bomber-qa-security-attempt-<A>.md`)
1. Call `invoke_subagent` with `TypeName: "lemming-bomber"`, `Workspace: "inherit"`, and `Model: "pro"`.
2. `lemming-bomber` runs `run_bomber_checks.py --include-cerberus-context` (parallel QA phases + git-diff-scoped SAST + automatic **Cerberus Three-Headed Gate** discovery when installed, with graceful fallback otherwise), audits Security/Performance/Architecture (plus `verify_wave.py --skip-tests` ownership/diff audit if Fused Final Gate), writes `06-bomber-qa-security-attempt-<A>.md`, and calls `state_manager.py record-qa` (with `--verify-tasks`/`--fail-tasks` and `--cerberus-verdict`/`--warnings-json`).

### Step 11: Evaluate Bomber Verdict & Auto-Healing (`Hotfix Wave`)
- **`"action": "PROCEED_TO_DEPLOY_OR_FINISH"`:** Proceed to **Stage 6 (Step 12)**.
- **`"action": "CREATE_HOTFIX_WAVE"`:** Call `state_manager.py add-hotfix-wave` and loop back to **Step 7**.
- **`"action": "CIRCUIT_BREAKER"`:** Stop execution and notify the user with the link to `06-bomber-qa-security-attempt-<A>.md`.

---

## Stage 6: Deterministic Deploy Short-Circuit (`evaluate-deploy`), `lemming-floater` & Final Summary (`08-final-summary.md`)

### Step 12: Run Deterministic Deploy Short-Circuit BEFORE Spawning `lemming-floater`
1. Run `state_manager.py evaluate-deploy`:
   ```bash
   python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py evaluate-deploy \
     --workspace "<workspace_root>" \
     --run-dir "<workspace_root>/.lemmings/runs/<run-id>"
   ```
2. **If `"should_invoke_floater": false`:** Deploy has already been deterministically recorded as `SKIPPED` (`07-floater-deploy-none.md`) with zero LLM overhead — proceed immediately to **Step 13**.
3. **If `"should_invoke_floater": true`:** Invoke `lemming-floater` (`TypeName: "lemming-floater"`, `Workspace: "inherit"`, `Model: "flash"`) to run `check_deploy_readiness.py`, execute deploy + smoke test, write `07-floater-deploy-<env>.md`, and call `state_manager.py record-deploy`.

### Step 13: Finalize Run & Generate `08-final-summary.md`
1. Run `state_manager.py finalize-run` via `run_command` to generate `<workspace_root>/.lemmings/runs/<run-id>/08-final-summary.md` and mark `00-run-status.json` as `"status": "COMPLETED"`, `"current_step": "08_COMPLETED"`:
   ```bash
   python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py finalize-run \
     --run-dir "<workspace_root>/.lemmings/runs/<run-id>" \
     --summary "<Resumo executivo das entregas, cobertura de testes, veredito de segurança e deploy>" \
     --overwrite-summary
   ```
2. Present a final summary to the user with clickable `file://` links to `08-final-summary.md`, `06-bomber-qa-security-attempt-<A>.md`, `03-backlog.md`, and `00-run-status.json`.
