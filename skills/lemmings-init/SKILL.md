---
name: lemmings-init
description: >-
  Initialize and configure Lemmings Squad (.lemmings/config.yaml, .lemmings/config.json,
  optional custom templates) and optionally set up CI/CD pipelines and deployment scaffolding
  (GitHub Actions, GitLab CI, Cloud Build, Git Hooks, Dockerfile, firebase.json) via lemming-basher.
---

# Lemmings Squad — Repository Initializer & CI/CD Consultant (`lemmings-init`)

Use this skill when the user asks to initialize Lemmings Squad in a repository (*"Initialize Lemmings in this project"*) or asks for help configuring CI/CD or cloud deployment (*"Configure CI/CD with Lemmings"*). Always communicate in the **user's language**.

> **Portable Script Path:** Resolve `<init_script>` relative to this `SKILL.md` file: [`./scripts/init_config.py`](./scripts/init_config.py) (use `python3` on macOS/Linux or `python` on Windows).

---

## Trigger 1: Repository Initialization + Smart Deploy Signal Detection

1. Run auto-discovery on `<workspace_root>`:
   ```bash
   python3 "<init_script>" --workspace "<workspace_root>"
   ```
   This discovers the stack, QA/build commands, `qa.cerberus_gate: "auto"`, v0.3 execution defaults, environment/secret variables (`env_scanner`), and deployment signals (`deploy_signals`), generating `.lemmings/config.yaml` and `.lemmings/config.json`.
2. Inspect `deploy_signals` in the JSON output:
   - **If `deploy_signals.should_suggest_cd == true`:** Show the detected infra/app signals, `recommended_target`, and `detected_secret_vars`, and ask via `ask_question`:
     - `(Recommended) Configure Continuous Integration (CI) + Guided Deploy/CD with lemming-basher (target: <recommended_target>)`
     - `Configure Continuous Integration (CI) only`
     - `Keep local .lemmings/config.yaml only for now`
   - **If `deploy_signals.should_suggest_cd == false` (e.g., pure library):** Ask via `ask_question`:
     - `(Recommended) Configure Continuous Integration (CI) only`
     - `Keep local .lemmings/config.yaml only for now`
     - `Also configure Deploy/CD manually with lemming-basher`

---

## Trigger 2: Guided CI/CD & Deployment Setup (`lemming-basher`)

When the user requests CI/CD or accepts the suggestion in Trigger 1, invoke `lemming-basher` via `invoke_subagent` (`TypeName: "lemming-basher"`, `Workspace: "inherit"`), passing `<init_script>`:
- **CI only:** Run `python3 "<init_script>" --workspace "<workspace_root>" --with-ci`.
- **Full CI + CD:** `lemming-basher` runs the 3-step guided interview (hosting target + `--scaffold-infra`, environment topology + smoke test, Zero-Trust secret references without ever requesting secret values in chat), updates workflows and `.lemmings/config.yaml`, and writes `.lemmings/cicd-pipeline-report.md`.
