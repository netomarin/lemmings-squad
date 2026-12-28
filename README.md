# Lemmings Squad — Deterministic Multi-Agent SDLC Plugin for Google Antigravity

> **From specification (or ad-hoc request) to Zero-Trust audited delivery:** Turn AI-assisted coding from monolithic chat sessions into a deterministic, Specification-Driven (SDD) and Domain-Driven (DDD) multi-agent pipeline with parallel DAG execution, git-diff ownership enforcement, optional Cerberus 3-pillar code review, and a local Spec Lifecycle Dashboard.

---

## Why Lemmings Squad?

Single-agent chat sessions degrade on medium-to-large features due to **context rot**, **self-grading bias** (the author grading its own shortcuts), **unbounded file collisions**, and **ephemeral chat state**.

**Lemmings Squad** packages a complete, non-invasive SDLC bundle natively for **Google Antigravity**:

* **Adaptive Stage 0 Triage (`lemmings-intake`):** Inspects code first (*Codebase First, Questions Second*). Small localized edits ($\le 3$ files, $\le 100$ lines, low risk) bypass Lemmings (`DIRECT`). Contained changes run `FAST_TRACK` (1 wave + Fused Final Gate). Multi-layer features run `FULL_SQUAD` with a Socratic **Grill-Me** interview and spec synthesis (`00-request-spec.md`).
* **Collision-Free DAG Ready-Queue (`state_manager.py`):** Auto-partitions same-wave file collisions into sequential waves with explicit `depends_on` ordering and dispatches unblocked downstream tasks immediately as soon as their dependencies are `VERIFIED` (no wave-barrier stalls).
* **Deterministic `run_workflow` Engine + Model Tiering (`lemmings_workflow.py`):** Runs the post-approval DAG loop directly in Python with **"Fast on First Try, Heavy on Retry"** (`flash` for Scout, Floater, and first-attempt Builders; automatic escalation to `pro` on retry or high-complexity/security tasks; `pro` for Inspector and Bomber).
* **Real `git diff` Zero-Trust Auditing (`verify_wave.py` & `run_bomber_checks.py`):** Enforces strict file ownership against `git diff` (`ownership_violations`), scans only diff-added lines (zero false positives on legacy `TODO`s, UI `<input placeholder="..." />`, or `RegExp.exec()`), runs QA stages concurrently via `ThreadPoolExecutor`, and executes local ecosystem SAST tools safely (`shell=False`).
* **Optional Cerberus Three-Headed Gate (`_cerberus_bridge.py`):** Automatically integrates with the **Cerberus** plugin when installed locally (`qa.cerberus_gate: "auto"`), using stack-aware Progressive Disclosure and mapping `BLOCKED` $\rightarrow$ auto-healing retries/hotfix waves and `APPROVED_WITH_WARNINGS` $\rightarrow$ non-blocking warnings in `08-final-summary.md` (with graceful fallback when Cerberus is absent).
* **Deterministic Deploy Short-Circuit & Anti-Production Guardrail:** `state_manager.py evaluate-deploy` skips spawning `lemming-floater` in milliseconds when no deploy is requested. Autonomous production deploys are strictly forbidden.
* **Built-In Local Spec Lifecycle Dashboard (`lemmings-dashboard`):** Zero-dependency Python 3 dashboard tracking First-Time-Right (FTR), spec lineage iterations, Grill-Me suggestion acceptance/rejection, Inspector first-pass rates, and post-delivery Human Code Churn via SHA-256 hashes.
* **Cross-Platform (macOS, Linux & Windows):** Exclusive file locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows), Python 3.9+ standard library only, zero hardcoded plugin paths.

---

## Installation

### Option 1: Antigravity Marketplace or CLI (Recommended)
Install directly from the **Google Antigravity Marketplace** or via the Antigravity CLI:

```bash
agy plugin install https://github.com/netomarin/lemmings-squad
```

No `install.sh` or external dependencies are required — everything works out of the box from any plugin directory on macOS, Linux, or Windows.

### Option 2: Local Manual Install & Optional Extras (CLI / Watcher Sidecar)
For local development or optional power-user CLI/watcher utilities:

```bash
./extras/install.sh                 # Copies plugin bundle + optional ~/.local/bin/lemmings CLI
./extras/install.sh --with-watcher  # Also installs optional sidecar watcher
```

---

## Quick Start (Zero-Friction Chat UX)

Lemmings Squad is **non-invasive**: it only activates when you explicitly invoke it, approve/resume an active `.lemmings/runs/` delivery, or initialize `.lemmings/config.yaml` in a repository. It always responds and writes plans/summaries in **your language**.

1. **Initialize a repository and discover QA/CI commands:**
   > *"Initialize Lemmings Squad in this repository and discover our QA and build commands"*
2. **Plan and implement a feature from a spec or conversational request:**
   > *"Use Lemmings Squad to plan and implement a new feature from `docs/specs/billing.spec.md`"*
   > *"Use Lemmings Squad to add refresh-token rotation with 5-attempt lockout"*
3. **Approve or resume a run from disk at any time:**
   > *"Approved, go ahead"* / *"Continue Lemmings"*
4. **Inspect delivery metrics and spec lineage:**
   > *"Open the Lemmings Spec Lifecycle Dashboard to review delivery metrics and lineage"*

---

## Included Components

### Skills (`skills/`)
| Skill | Purpose |
| :--- | :--- |
| **[`lemmings-init`](skills/lemmings-init/SKILL.md)** | Auto-discovers stack, QA/build commands, secret env vars, and deploy signals; generates `.lemmings/config.yaml` and optionally configures CI/CD via `lemming-basher`. |
| **[`lemmings-intake`](skills/lemmings-intake/SKILL.md)** | Stage 0 adaptive triage (`DIRECT` vs `FAST_TRACK` vs `FULL_SQUAD`), Grill-Me requirement interview, and `00-request-spec.md` synthesis. |
| **[`lemmings-orchestrate`](skills/lemmings-orchestrate/SKILL.md)** | Full state machine (`00`..`08`), DAG Ready-Queue validation, `run_workflow` execution (`lemmings_workflow.py`), Fused Final Gate, Cerberus bridge, and final summary. |
| **[`lemmings-dashboard`](skills/lemmings-dashboard/SKILL.md)** | Launches the live local web dashboard (`http://127.0.0.1:8765`), exports a standalone HTML report, or prints JSON KPIs directly in chat. |

### Specialized Agents (`agents/`)
| Agent | Role | Code Write Access | Default Model Tier |
| :--- | :--- | :--- | :--- |
| **[`lemming-commander`](agents/lemming-commander.md)** | Tech Lead, Adaptive Triage & DAG Orchestrator | Orchestration & plans | Inherit / `pro` |
| **[`lemming-scout`](agents/lemming-scout.md)** | Spec & Codebase Reconnaissance (`01-scout-report.md`) | Read-only (no shell) | `flash` |
| **[`lemming-builder`](agents/lemming-builder.md)** | Parallel Task Developer & Unit Test Author | Restricted to task `target_files` & `test_files` | `flash` $\rightarrow$ `pro` on retry |
| **[`lemming-inspector`](agents/lemming-inspector.md)** | Independent Zero-Trust Diff & Ownership Auditor | Read-only (no file-write tools) | `pro` |
| **[`lemming-bomber`](agents/lemming-bomber.md)** | Global QA, Regression, SAST & Cerberus Gate | Read-only on app code (`06-*.md` only) | `pro` |
| **[`lemming-floater`](agents/lemming-floater.md)** | Non-Production Staging/Test Deploy & Smoke Test | Deploy execution (never prod; short-circuited when unused) | `flash` |
| **[`lemming-basher`](agents/lemming-basher.md)** | CI/CD Pipeline Architect & Infra Scaffolder | Workflows & infra files (`Dockerfile`, `firebase.json`) | Inherit |

---

## Architecture Overview

```mermaid
flowchart TD
    Req["Request or Spec File"] --> Stage0{"Stage 0: Triage & Grill-Me\n(lemmings-intake)"}
    Stage0 -- "Localized / <= 3 files\n(DIRECT)" --> Direct["Native Antigravity Flow\n+ record-direct telemetry"]
    Stage0 -- "FAST_TRACK / FULL_SQUAD" --> Stage1["Stage 1: Plan & Approval Gate\n00-request-spec.md -> 01-scout-report.md (full) -> 02-implementation-plan.md"]
    Stage1 -- "Approved" --> Stage2["Stage 2: DAG Validation & Auto-Partition\n03-backlog.json & 03-backlog.md"]
    Stage2 --> WF["run_workflow (lemmings_workflow.py)\nDAG Ready-Queue + Model Tiering + with_budget"]
    WF --> Build["Parallel lemming-builder\n(flash -> pro on retry, compact JSON)"]
    Build --> Inspect["lemming-inspector (pro)\nverify_wave.py (git-diff ownership + parallel tests)"]
    Inspect -- "FAILED_VALIDATION" --> Build
    Inspect -- "Final Batch / All Verified" --> Bomber["Stage 5: lemming-bomber (pro)\nFused Final Gate + parallel QA + Cerberus Gate"]
    Bomber -- "FAILED (retry / Hotfix Wave)" --> Build
    Bomber -- "PASSED" --> Eval{"evaluate-deploy\nShort-Circuit"}
    Eval -- "none / disabled" --> Final["Stage 6: 08-final-summary.md\n+ Dashboard Telemetry"]
    Eval -- "staging / test" --> Floater["lemming-floater (flash)\nPre-flight + Deploy + Smoke Test"]
    Floater --> Final
```

---

## Running Tests & Plugin Validation

```bash
# Run cross-platform unit & Marketplace contract test suite (zero external deps)
python3 -m unittest discover -s tests -v

# Validate plugin manifest & structure with Antigravity CLI (when installed)
agy plugin validate --strict .
```

See [SECURITY.md](SECURITY.md) for security guardrails and [CHANGELOG.md](CHANGELOG.md) for release notes.
