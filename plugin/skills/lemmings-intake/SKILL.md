---
name: lemmings-intake
description: >-
  Adaptive complexity triage (Direct Antigravity vs Fast-Track Lemmings vs Full Squad),
  interactive Grill-Me requirement & decision tree interview (Codebase First, Questions Second),
  and automatic specification synthesis (00-request-spec.md) when the user requests a change,
  feature, refactoring, or bugfix without a pre-existing spec file.
---

# Lemmings Squad — Adaptive Triage, Grill-Me Interview & Spec Synthesis (`lemmings-intake`)

Use this skill whenever the user asks for a change, bugfix, refactoring, or feature **without providing a ready-made specification file**, or whenever you need to decide whether a request warrants the full Lemmings Squad, a streamlined Fast-Track run, or direct execution in Antigravity's native flow.

---

## 1. Stage 0: Quick Codebase Pre-Check ("Codebase First, Questions Second")

Before classifying complexity or asking the user any question, perform a fast, silent reconnaissance (1–3 read/search tool calls):
1. Locate the files, modules, classes, or tests directly mentioned or implied by the user's request.
2. **Golden Rule of `grill-me`:** **NEVER ask the user a question that can be answered by reading the codebase** (e.g., framework used, current function signature, existing database column names, current test runner, or where a route is defined). Discover those facts from the code first.

---

## 2. Complexity Triage Matrix (`DIRECT` vs `FAST_TRACK` vs `FULL_SQUAD`)

After the quick codebase pre-check, classify the request into one of three execution tiers:

| Tier | Execution Mode | Criteria (When to Choose) | Action to Take |
| :--- | :--- | :--- | :--- |
| **Tier 0** | **`DIRECT` (Fluxo Nativo Antigravity — Sem Lemmings)** | • Localized, low-risk change ($\le 3$ files, $\le 100$ lines of straightforward logic, clear scope, zero cross-module contract or schema change).<br/>• Examples: fixing typos/UI copy/styles, adjusting config/constants, adding simple fields/validations, exploratory spikes, or fixing straightforward localized bugs. | **Bypass Lemmings completely.**<br/>1. State in 1 concise line why Lemmings is not needed and what the minimum necessary action is (target file(s) + local test command).<br/>2. Let Antigravity execute the edit and run the verification test directly in the current turn (and log `state_manager.py record-direct`). |
| **Tier 1** | **`FAST_TRACK` (Lemmings Enxuto — 1 Wave + Fused Final Gate)** | • Contained bugfix or small-to-medium feature (2–5 files within a single module/bounded context, 1 Wave with 1–3 tasks).<br/>• Benefits from Zero-Trust validation + global QA/AppSec, but skips `lemming-scout` and merges `Inspector` + `Bomber` into a single **Fused Final Gate**. | **Run Streamlined Lemmings (`--mode fast_track`).**<br/>1. Run a brief Grill-Me check (1 batched `ask_question` call if any behavioral detail is open).<br/>2. Materialize `.lemmings/runs/<run-id>/00-request-spec.md`.<br/>3. Skip `lemming-scout`, write a concise `02-implementation-plan.md`, and upon approval run Builders (`flash`, escalating to `pro` on retry) $\rightarrow$ **Fused Final Gate** (`lemming-bomber` + `verify_wave.py --skip-tests`) $\rightarrow$ `evaluate-deploy` short-circuit. |
| **Tier 2** | **`FULL_SQUAD` (Lemmings Completo — DAG Ready-Queue + `run_workflow`)** | • New domain features, cross-layer changes (DDD: Domain + Application + Infrastructure), multi-module refactorings, security-critical workflows, or explicit specs. | **Run Full Lemmings (`--mode full`).**<br/>1. Conduct the **Grill-Me Decision Interview** until shared understanding is reached.<br/>2. Materialize `.lemmings/runs/<run-id>/00-request-spec.md` (or `docs/specs/<slug>.spec.md` for new domain features).<br/>3. Dispatch `lemming-scout` (`Model: "flash"`), write `02-implementation-plan.md`, and after approval execute the DAG Ready-Queue pipeline via `run_workflow` (`lemmings_workflow.py`). |

---

## 3. The Grill-Me Interactive Interview Protocol

When a request has open design branches, missing edge cases, or behavioral ambiguities (in Tier 1 or Tier 2 without a complete spec), interview the user before generating the Lemmings plan:

1. **Explore the Codebase First:** Verify existing behavior and constraints in code so your questions are grounded in the real architecture.
2. **Provide a Recommended Option (`(Recommended)`):** For every question posed via `ask_question`, place your recommended engineering/product choice first, prefixed with `(Recommended)`, explaining briefly why it fits the codebase.
3. **Adaptive Interview Rhythm:**
   - **Focused Change / Bugfix (1–3 open points):** Ask all clarifying questions in a **single `ask_question` tool call** (with 1–3 structured questions) so the user can confirm everything in one click.
   - **Open-Ended Feature / Architectural Redesign:** Walk down each branch of the decision tree iteratively (Grill-Me / Socratic style), resolving foundational decisions first before asking about downstream details, until shared understanding is reached.
4. **Checklist of Dimensions to Clarify (Only ask what is genuinely open):**
   - **Expected Behavior & Invariants:** What should happen on the happy path and what business rules must never be violated?
   - **Edge Cases & Error Handling:** How should invalid inputs, nulls, timeouts, or unauthorized states be handled?
   - **Scope Boundaries (Guardrails):** What files/modules or legacy behaviors must remain untouched?
   - **Verification Criteria:** How will we prove the change works (unit test scenarios, reproduction test for a bugfix)?

---

## 4. Synthesizing the Spec (`00-request-spec.md`), Telemetry & Handing Off to Lemmings

Once requirements are clear (either immediately or after the Grill-Me interview):

0. **If Mode is `DIRECT` (Bypass Lemmings):**
   - Execute the change and test directly in Antigravity's native flow, and record the lightweight telemetry entry so the developer's Dashboard (`lemmings dashboard`) tracks 100% of AI work and any post-spec iterations:
     ```bash
     python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py record-direct \
       --workspace "<workspace_root>" \
       --title "<título curto da alteração>" \
       --summary "<como foi resolvido>" \
       --files "path/to/file1,path/to/file2" \
       --work-type "<feature|bugfix|refactor|chore>" \
       --iteration-type "<initial_delivery|spec_refinement|post_delivery_bugfix>"
     ```

1. **Initialize the Run in `state_manager.py` (for `FAST_TRACK` and `FULL_SQUAD`):**
   ```bash
   python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py init-run \
     --workspace "<workspace_root>" \
     --run-id "<YYYYMMDD>-<slug>" \
     --title "<Título da Story ou Use Case>" \
     --mode "<full|fast_track>" \
     --work-type "<feature|bugfix|refactor|chore>" \
     --iteration-type "<initial_delivery|spec_refinement|post_delivery_bugfix>" \
     --prompt "<resumo do pedido>"
   ```
   *(If this run refines or fixes a bug from a previous run, pass `--parent-run "<previous_run_id>"` so the Dashboard links them under the same `spec_lineage_id`).*

2. **Record Grill-Me Suggestion Acceptance / Rejection (`record-interaction`):**
   - Whenever you asked `N` questions with `(Recommended)` options during the Grill-Me interview, record how many recommendations were offered vs. rejected/overridden by the developer:
     ```bash
     python3 ~/.gemini/config/plugins/lemmings-squad/skills/lemmings-orchestrate/scripts/state_manager.py record-interaction \
       --run-dir "<workspace_root>/.lemmings/runs/<run-id>" \
       --type grill_question \
       --questions-asked <N> \
       --suggestions-offered <N> \
       --suggestions-rejected <R> \
       --reason "<resumo das sugestões que o dev recusou/alterou, se houver>"
     ```

2. **Write the Confirmed Specification to `<workspace_root>/.lemmings/runs/<run-id>/00-request-spec.md`:**
   Use `write_to_file` (`Overwrite: true`) following `templates/00-request-spec.template.md`:
   - **Section 1:** Original request and objective.
   - **Section 2:** Codebase pre-check findings (impacted files, current behavior).
   - **Section 3:** Confirmed decisions from the Grill-Me interview.
   - **Section 4:** Scope boundaries (In-Scope vs Out-of-Scope guardrails).
   - **Section 5:** Verifiable Acceptance Criteria (`[AC-01]`, `[AC-02]`, ... in Given/When/Then format).

3. **Transition Automatically into `lemmings-orchestrate`:**
   - If `execution_mode == "fast_track"`: Write `<workspace_root>/.lemmings/runs/<run-id>/02-implementation-plan.md` directly (using the Stage 0 codebase pre-check instead of spawning a separate `lemming-scout`) and present the plan approval gate.
   - If `execution_mode == "full"`: Dispatch `lemming-scout` pointing to `.lemmings/runs/<run-id>/00-request-spec.md` to produce `01-scout-report.md`, then write `02-implementation-plan.md` and present the plan approval gate.
