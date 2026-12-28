# Security Policy & Guardrails

## Built-In Security Guardrails

Lemmings Squad is designed around **Zero-Trust** and **Least-Privilege** principles for autonomous multi-agent execution:

1. **Strict File Ownership Enforced via `git diff`:**
   - `lemming-builder` is restricted to its assigned `target_files` and `test_files`.
   - `verify_wave.py` deterministically audits `git diff` / `git status` against the run baseline (`-c core.quotepath=false`) and flags any out-of-scope file modifications as `ownership_violations`.
2. **Read-Only Audit Subagents:**
   - `lemming-scout` runs with `commandExecutionPolicy: off`.
   - `lemming-inspector` has no file-write tools (`write_to_file` removed) and records verdicts via atomic JSON updates.
   - `lemming-bomber` never edits application source code.
3. **Autonomous Production Deploy Prohibition:**
   - `lemming-floater` is strictly prohibited from deploying to production (`prod`/`production`) and requires explicit user confirmation for external deploy commands (no `commandExecutionPolicy: auto`).
   - Non-deploy runs short-circuit deterministically in `state_manager.py evaluate-deploy` without spawning `lemming-floater`.
4. **Command Injection & Path Traversal Prevention:**
   - All `run_id` values must match `^[a-zA-Z0-9_-]+$` and resolve strictly inside `<workspace>/.lemmings/runs/` (`is_relative_to`).
   - All file paths in `03-backlog.json` are validated against path traversal (`resolve_safe_workspace_file` and `validate_safe_relative_path`).
   - Ecosystem SAST scanners (`bandit`, `gitleaks`, `semgrep`, `npm audit`) are executed via explicit `argv` lists (`shell=False`) with `--` argument termination.
5. **Indirect Prompt Injection Defenses:**
   - `lemmings_workflow.py` wraps untrusted task metadata and tool outputs inside explicit `<untrusted_task_data>` / `<untrusted_tool_output>` delimiters with an explicit non-instruction guard.
6. **Bounded Consumption (`with_budget` & Circuit Breakers):**
   - `lemmings_workflow.py` enforces `with_budget(max_agents, max_seconds)`, per-script subprocess timeouts, and hard retry limits (`max_task_retries`, `max_qa_retries`).
7. **Zero Secret Leakage in Chat:**
   - `lemming-basher` never requests raw secret values or private keys in chat; CI/CD workflows use secret references (`${{ secrets.* }}`) and `.env.example` contains empty placeholders only.

## Reporting a Vulnerability

If you discover a security vulnerability in Lemmings Squad, please report it via GitHub Security Advisories at https://github.com/netomarin/lemmings-squad/security/advisories/new rather than opening a public issue.
