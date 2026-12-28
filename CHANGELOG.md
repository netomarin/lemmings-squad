# Changelog

All notable changes to **Lemmings Squad** are documented in this file.

## [1.0.0] — 2026-12-28
### Marketplace-Ready Plugin Restructure
- **Root Plugin Layout:** Promoted `plugin.json`, `agents/`, `skills/`, `rules/AGENTS.md`, and `assets/logo.svg` to the repository root so Antigravity Marketplace and `agy plugin install` work out of the box without running `install.sh`.
- **Zero Hardcoded Paths:** Removed all `~/.gemini/config/plugins/lemmings-squad/` path assumptions across all agents and skills; scripts resolve relative to the loaded skill directory.
- **Cross-Platform Support (Windows + macOS + Linux):** Replaced POSIX-only `fcntl.flock` with cross-platform file locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) and OS-aware cloud CLI remediation hints.
- **Non-Invasive `rules/AGENTS.md`:** Consolidated protocol into plain-Markdown `rules/AGENTS.md` that activates only on explicit Lemmings invocation, active `.lemmings/runs/`, or opted-in `.lemmings/config.yaml`.
- **New `lemmings-dashboard` Skill:** Exposed the local Spec Lifecycle Dashboard directly as a native skill (no external CLI binary required).
- **Least-Privilege Hardening:** Removed `write_to_file` from `lemming-inspector` and removed `commandExecutionPolicy: auto` from `lemming-floater` and `lemming-basher`.
- **Marketplace Metadata & Docs:** Added `$schema`, 3 `suggestedPrompts`, `author`, `homepage`, `repository`, `license`, `keywords` in `plugin.json`, standardized English documentation with user-language adaptation, added `SECURITY.md`, `CHANGELOG.md`, and multi-OS GitHub Actions CI.
- **Extras Separation:** Moved optional power-user CLI (`extras/cli/lemmings`), sidecar watcher (`extras/sidecar/`), and local installer (`extras/install.sh`) out of the core plugin bundle.

## [0.3.0] — 2026-12-28
- Added DAG Ready-Queue scheduling (`next-ready-tasks`), collision-free auto-partitioning (`validate-backlog`), Model Tiering (`flash` $\rightarrow$ `pro` on retry), Fused Final Gate (`record-qa --verify-tasks/--fail-tasks`), compact JSON reports, deterministic `run_workflow` orchestration (`lemmings_workflow.py`), deterministic Floater short-circuit (`evaluate-deploy`), batched git-diff ownership & anti-pattern auditing (`_git_audit.py`), parallel QA stages (`run_bomber_checks.py`), and optional Cerberus Three-Headed Gate integration (`_cerberus_bridge.py`).

## [0.2.0] — 2026-11-20
- Added Stage 0 Adaptive Triage, Grill-Me intake interview, spec lineage telemetry, human code churn tracking, and the local Spec Lifecycle Dashboard.

## [0.1.0] — 2026-10-01
- Initial release of the Lemmings Squad multi-agent SDLC framework.
