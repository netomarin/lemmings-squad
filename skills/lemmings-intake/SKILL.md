---
name: lemmings-intake
description: >-
  Adaptive complexity triage (Direct Antigravity vs Fast-Track Lemmings vs Full Squad),
  interactive Grill-Me requirement interview (Codebase First, Questions Second), and
  automatic specification synthesis (00-request-spec.md) when the user asks Lemmings Squad
  to implement a feature, refactoring, or bugfix without a pre-existing spec file.
---

# Lemmings Squad — Adaptive Triage, Grill-Me Interview & Spec Synthesis (`lemmings-intake`)

Use this skill when the user invokes **Lemmings Squad** for a change, bugfix, refactoring, or feature **without providing a ready-made specification file**. Always communicate and write specs in the **user's language**.

> **Portable Script Path:** Resolve `<orchestrate_scripts>` relative to this `SKILL.md` file:
> [`../lemmings-orchestrate/scripts/`](../lemmings-orchestrate/scripts/) (use `python3` on macOS/Linux or `python` on Windows).

---

## 1. Stage 0: Quick Codebase Pre-Check ("Codebase First, Questions Second")

Before classifying complexity or asking the user any question, perform a fast, silent reconnaissance (1–3 read/search calls):
1. Locate the files, modules, classes, or tests directly mentioned or implied by the request.
2. **Golden Rule:** **NEVER ask the user a question that can be answered by reading the codebase** (framework, function signature, DB schema, test runner, route definitions).

---

## 2. Complexity Triage Matrix (`DIRECT` vs `FAST_TRACK` vs `FULL_SQUAD`)

| Tier | Execution Mode | Criteria (When to Choose) | Action to Take |
| :--- | :--- | :--- | :--- |
| **Tier 0** | **`DIRECT` (Native Antigravity — Bypass Lemmings)** | • Localized, low-risk change ($\le 3$ files, $\le 100$ lines of straightforward logic, clear scope, zero cross-module contract or schema change).<br/>• Examples: UI copy/style tweaks, config/constant adjustments, simple field/validation, spikes, or obvious localized bugs. | **Bypass Lemmings completely.**<br/>1. State in 1 concise line why Lemmings is skipped and what minimum edit + local test will run.<br/>2. Execute directly in Antigravity's native flow and log telemetry via `state_manager.py record-direct`. |
| **Tier 1** | **`FAST_TRACK` (Streamlined 1-Wave + Fused Final Gate)** | • Contained bugfix or small-to-medium feature (2–5 files in one module/bounded context, 1 Wave with 1–3 tasks).<br/>• Benefits from Zero-Trust validation + global QA/AppSec without spawning `lemming-scout` or duplicating Inspector + Bomber test runs. | **Run Streamlined Lemmings (`--mode fast_track`).**<br/>1. Run a brief batched `ask_question` check if any behavioral detail is open.<br/>2. Synthesize `.lemmings/runs/<run-id>/00-request-spec.md`.<br/>3. Skip `lemming-scout`, write concise `02-implementation-plan.md`, and after approval run Builders (`flash`, escalating to `pro` on retry) $\rightarrow$ **Fused Final Gate** (`Bomber` + optional Cerberus) $\rightarrow$ `evaluate-deploy` short-circuit. |
| **Tier 2** | **`FULL_SQUAD` (Full DAG Ready-Queue + `run_workflow`)** | • New domain features, cross-layer changes (DDD: Domain + Application + Infrastructure), multi-module refactorings, security-critical workflows, or explicit specs. | **Run Full Lemmings (`--mode full`).**<br/>1. Conduct the **Grill-Me Decision Interview** until shared understanding is reached.<br/>2. Synthesize `.lemmings/runs/<run-id>/00-request-spec.md`.<br/>3. Dispatch `lemming-scout` (`Model: "flash"`), write `02-implementation-plan.md`, and after approval execute the DAG pipeline via `run_workflow` (`lemmings_workflow.py`). |

---

## 3. The Grill-Me Interactive Interview Protocol

When requirements have open design branches or missing edge cases:
1. **Explore the Codebase First:** Ground every question in real code findings.
2. **Put `(Recommended)` First:** Always place your recommended option first in `ask_question`, prefixed with `(Recommended)` with a brief rationale.
3. **Adaptive Rhythm:** Use 1 batched `ask_question` call (1–3 questions) for focused changes, or iterative decision-tree questioning for open-ended architecture design.
4. **Only Ask What Is Open:** Clarify expected behavior/invariants, edge cases/error handling, out-of-scope guardrails, and verifiable acceptance criteria.

---

## 4. Telemetry, Spec Synthesis & Handoff

1. **If `DIRECT` (Bypass Lemmings):** Execute directly and record lightweight telemetry:
   ```bash
   python3 "<orchestrate_scripts>/state_manager.py" record-direct \
     --workspace "<workspace_root>" \
     --title "<short title>" \
     --summary "<how it was resolved>" \
     --files "path/to/file1,path/to/file2" \
     --work-type "<feature|bugfix|refactor|chore>" \
     --iteration-type "<initial_delivery|spec_refinement|post_delivery_bugfix>"
   ```
2. **If `FAST_TRACK` or `FULL_SQUAD`:**
   - Initialize the run (`--parent-run` when iterating/fixing a previous delivery):
     ```bash
     python3 "<orchestrate_scripts>/state_manager.py" init-run \
       --workspace "<workspace_root>" \
       --run-id "<YYYYMMDD>-<slug>" \
       --title "<Story or Use Case Title>" \
       --mode "<full|fast_track>" \
       --work-type "<feature|bugfix|refactor|chore>" \
       --iteration-type "<initial_delivery|spec_refinement|post_delivery_bugfix>" \
       --prompt "<request summary>"
     ```
   - Record Grill-Me recommendation acceptance/rejection:
     ```bash
     python3 "<orchestrate_scripts>/state_manager.py" record-interaction \
       --run-dir "<workspace_root>/.lemmings/runs/<run-id>" \
       --type grill_question \
       --questions-asked <N> \
       --suggestions-offered <N> \
       --suggestions-rejected <R> \
       --reason "<summary of developer overrides, if any>"
     ```
   - Write `<workspace_root>/.lemmings/runs/<run-id>/00-request-spec.md` (following [`../lemmings-orchestrate/resources/templates/00-request-spec.template.md`](../lemmings-orchestrate/resources/templates/00-request-spec.template.md)) and transition automatically into `lemmings-orchestrate`.
