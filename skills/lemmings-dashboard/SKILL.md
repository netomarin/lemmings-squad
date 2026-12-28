---
name: lemmings-dashboard
description: >-
  Open, export, or inspect the Lemmings Squad Spec Lifecycle Dashboard (First-Time-Right,
  spec lineage iterations, Grill-Me suggestion rejection rate, Zero-Trust inspector pass rate,
  and post-delivery human code churn) without requiring any external CLI installation.
---

# Lemmings Squad — Local Spec Lifecycle Dashboard (`lemmings-dashboard`)

Use this skill when the user asks to view Lemmings metrics, open the developer dashboard, export an HTML metrics report, or inspect spec lineage and delivery quality across one or all local repositories. Always respond in the **user's language**.

> **Portable Script Path:** Resolve `<dashboard_script>` relative to this `SKILL.md` file:
> [`../lemmings-orchestrate/scripts/dashboard_server.py`](../lemmings-orchestrate/scripts/dashboard_server.py) (use `python3` on macOS/Linux or `python` on Windows). Zero external dependencies required (Python 3.9+ standard library only).

---

## Supported Actions

1. **Inspect Metrics Directly in Chat (Fast JSON Summary):**
   ```bash
   python3 "<dashboard_script>" --workspace "<workspace_root>" --all-workspaces --json
   ```
   Summarize key KPIs cleanly for the user: total stories/lineages, First-Time-Right (FTR) rate, Grill-Me suggestion rejection rate, Inspector first-pass rate, post-delivery bugfix count, and post-delivery Human Code Churn.

2. **Export a Standalone Self-Contained HTML Dashboard (Best for Sharing / Headless Environments):**
   ```bash
   python3 "<dashboard_script>" \
     --workspace "<workspace_root>" \
     --all-workspaces \
     --export-html "<workspace_root>/.lemmings/dashboard.html"
   ```
   Return a clickable `file://` link to `<workspace_root>/.lemmings/dashboard.html`.

3. **Start the Interactive Local Web Dashboard (`http://127.0.0.1:8765`):**
   - Launch as a background daemon (`IsDaemon: true`) when the user asks to open the live dashboard:
     ```bash
     python3 "<dashboard_script>" --workspace "<workspace_root>" --all-workspaces --host 127.0.0.1 --port 8765
     ```
   - Share the live URL (`http://127.0.0.1:8765`) with the user (or use `--no-browser` on remote/SSH hosts).
