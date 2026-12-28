#!/usr/bin/env python3
"""
Lemmings Squad — Local Developer & Spec Lifecycle Dashboard (`dashboard_server.py`).

Provides:
  1. Multi-workspace aggregation of `.lemmings/runs/*` and `.lemmings/telemetry/direct-runs.jsonl`.
  2. Spec Lineage lifecycle diagnostics:
     - First-Time-Right (FTR) score
     - AI Suggestion Rejection Rate (Grill-Me overrides) & Plan Revisions
     - Post-delivery iterations (`spec_refinement` vs `post_delivery_bugfix`)
     - Post-run Manual Git Edits (`human_modified_files` / `human_churn_rate`)
     - Internal Zero-Trust quality (Inspector first-pass rate & Bomber hotfix waves)
  3. Self-contained HTML export (`--export-html`) and live local HTTP server (`--port 8765`).
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
from typing import Any, Dict, List
import webbrowser

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from state_manager import compute_workspace_metrics, now_iso  # noqa: E402


def discover_all_workspaces(primary_workspace: Path, include_registered: bool = True) -> List[Path]:
    paths: List[Path] = []
    primary = primary_workspace.resolve()
    if primary.is_dir():
        paths.append(primary)

    if include_registered:
        reg_file = Path.home() / ".lemmings" / "workspaces.json"
        if reg_file.exists():
            try:
                data = json.loads(reg_file.read_text(encoding="utf-8"))
                for item in data.get("workspaces", []):
                    p = Path(item).expanduser().resolve()
                    if p.is_dir() and p not in paths:
                        paths.append(p)
            except Exception:
                pass
    return paths


def aggregate_multi_workspace_metrics(workspaces: List[Path]) -> Dict[str, Any]:
    per_ws: List[Dict[str, Any]] = []
    all_lineages: List[Dict[str, Any]] = []
    all_runs: List[Dict[str, Any]] = []

    for ws in workspaces:
        try:
            m = compute_workspace_metrics(ws, persist_index=True)
            per_ws.append(
                {
                    "workspace": m["workspace"],
                    "repository_name": m["repository_name"],
                    "kpis": m["kpis"],
                }
            )
            all_lineages.extend(m.get("spec_lineages", []))
            all_runs.extend(m.get("runs", []))
        except Exception:
            continue

    total_lineages = len(all_lineages)
    ftr_specs = sum(1 for l in all_lineages if l.get("first_time_right"))
    offered = sum(int(l.get("suggestions_offered", 0)) for l in all_lineages)
    rejected = sum(int(l.get("suggestions_rejected", 0)) for l in all_lineages)
    plan_revs = sum(int(l.get("plan_revisions", 0)) for l in all_lineages)
    refinements = sum(int(l.get("refinement_iterations", 0)) for l in all_lineages)
    post_bugs = sum(int(l.get("post_delivery_bugfixes", 0)) for l in all_lineages)
    total_tasks = sum(int(r.get("total_tasks", 0)) for r in all_runs)
    first_pass_tasks = sum(int(r.get("first_pass_tasks", 0)) for r in all_runs)
    hotfix_waves = sum(int(r.get("hotfix_waves", 0)) for r in all_runs)
    human_churn_runs = sum(1 for r in all_runs if r.get("human_modified_files"))

    global_kpis = {
        "total_repositories": len(per_ws),
        "total_specs_or_stories": total_lineages,
        "total_runs": len(all_runs),
        "runs_by_mode": {
            "full": sum(1 for r in all_runs if r.get("execution_mode") == "full"),
            "fast_track": sum(1 for r in all_runs if r.get("execution_mode") == "fast_track"),
            "direct": sum(1 for r in all_runs if r.get("execution_mode") == "direct"),
        },
        "first_time_right_specs": ftr_specs,
        "first_time_right_rate": round(ftr_specs / total_lineages, 4) if total_lineages > 0 else 0.0,
        "suggestions_offered": offered,
        "suggestions_rejected": rejected,
        "suggestion_rejection_rate": round(rejected / offered, 4) if offered > 0 else 0.0,
        "total_plan_revisions": plan_revs,
        "total_refinement_iterations": refinements,
        "total_post_delivery_bugfixes": post_bugs,
        "total_tasks": total_tasks,
        "first_pass_inspector_rate": round(first_pass_tasks / total_tasks, 4) if total_tasks > 0 else 0.0,
        "total_bomber_hotfix_waves": hotfix_waves,
        "runs_with_human_code_churn": human_churn_runs,
    }

    return {
        "ok": True,
        "generated_at": now_iso(),
        "repositories": per_ws,
        "kpis": global_kpis,
        "spec_lineages": all_lineages,
        "runs": all_runs,
    }


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Lemmings Squad — Developer & Spec Lifecycle Dashboard</title>
  <style>
    :root {
      --bg: #0b1020;
      --card: #131b31;
      --card-hover: #192340;
      --border: #263459;
      --text: #e8eefc;
      --muted: #94a3b8;
      --primary: #38bdf8;
      --success: #22c55e;
      --warning: #f59e0b;
      --danger: #ef4444;
      --purple: #a855f7;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
      padding: 24px;
    }
    .container { max-width: 1360px; margin: 0 auto; }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 16px;
      padding-bottom: 20px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 24px;
    }
    header h1 { font-size: 1.5rem; font-weight: 700; display: flex; align-items: center; gap: 10px; }
    .subtitle { color: var(--muted); font-size: 0.9rem; margin-top: 4px; }
    .controls { display: flex; gap: 12px; align-items: center; }
    select, input {
      background: var(--card);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 0.9rem;
    }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 16px;
      margin-bottom: 28px;
    }
    .kpi-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
    }
    .kpi-label { font-size: 0.8rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-value { font-size: 1.85rem; font-weight: 700; margin: 6px 0 4px; }
    .kpi-sub { font-size: 0.82rem; color: var(--muted); }
    .section-title { font-size: 1.15rem; font-weight: 600; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }
    .lineage-list { display: flex; flex-direction: column; gap: 16px; margin-bottom: 32px; }
    .lineage-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px 20px;
      transition: background 0.15s;
    }
    .lineage-card:hover { background: var(--card-hover); }
    .lineage-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .badge {
      font-size: 0.75rem;
      font-weight: 600;
      padding: 3px 9px;
      border-radius: 999px;
      border: 1px solid transparent;
    }
    .badge-ftr { background: rgba(34, 197, 94, 0.15); color: #4ade80; border-color: rgba(34, 197, 94, 0.35); }
    .badge-warn { background: rgba(245, 158, 11, 0.15); color: #fbbf24; border-color: rgba(245, 158, 11, 0.35); }
    .badge-bug { background: rgba(239, 68, 68, 0.15); color: #f87171; border-color: rgba(239, 68, 68, 0.35); }
    .badge-mode { background: rgba(56, 189, 248, 0.15); color: #38bdf8; border-color: rgba(56, 189, 248, 0.35); }
    .badge-purple { background: rgba(168, 85, 247, 0.15); color: #c084fc; border-color: rgba(168, 85, 247, 0.35); }
    .diag-box {
      background: rgba(15, 23, 42, 0.65);
      border-left: 3px solid var(--primary);
      padding: 10px 14px;
      border-radius: 6px;
      font-size: 0.86rem;
      margin-bottom: 14px;
    }
    .diag-box ul { margin-left: 18px; }
    .timeline {
      display: flex;
      flex-direction: column;
      gap: 10px;
      border-left: 2px dashed var(--border);
      margin-left: 10px;
      padding-left: 16px;
    }
    .run-item {
      background: rgba(255, 255, 255, 0.02);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 14px;
    }
    .run-top { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; font-weight: 600; font-size: 0.92rem; }
    .run-meta { font-size: 0.82rem; color: var(--muted); margin-top: 4px; }
    .tasks-table {
      width: 100%;
      border-collapse: collapse;
      margin-top: 10px;
      font-size: 0.82rem;
    }
    .tasks-table th, .tasks-table td {
      text-align: left;
      padding: 6px 8px;
      border-top: 1px solid var(--border);
    }
    .tasks-table th { color: var(--muted); font-weight: 600; }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.78rem;
      background: rgba(255, 255, 255, 0.06);
      padding: 2px 5px;
      border-radius: 4px;
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>🐹 Lemmings Squad — Developer & Spec Lifecycle Dashboard</h1>
        <div class="subtitle">Métricas locais de Stories/Use Cases, Taxa de Recusa de Sugestões (Grill-Me), Iterações por Spec, Bugs Pós-Entrega e Qualidade Zero-Trust</div>
      </div>
      <div class="controls">
        <select id="repoFilter">
          <option value="ALL">Todos os Repositórios</option>
        </select>
        <input type="text" id="searchInput" placeholder="Filtrar por spec, task ou arquivo..." />
      </div>
    </header>

    <div class="kpi-grid" id="kpiGrid"></div>

    <div class="section-title">🧬 Ciclo de Vida por Spec / Story (Linhagem de Entrega, Iterações, Recusas & Bugs)</div>
    <div class="lineage-list" id="lineageList"></div>
  </div>

  <script id="initialData" type="application/json">__INITIAL_PAYLOAD_JSON__</script>
  <script>
    const DATA = JSON.parse(document.getElementById('initialData').textContent);
    const repoSelect = document.getElementById('repoFilter');
    const searchInput = document.getElementById('searchInput');

    const repos = Array.from(new Set((DATA.spec_lineages || []).map(l => l.repository_name)));
    repos.forEach(r => {
      const opt = document.createElement('option');
      opt.value = r;
      opt.textContent = r;
      repoSelect.appendChild(opt);
    });

    function pct(val) {
      return (Number(val || 0) * 100).toFixed(0) + '%';
    }

    function render() {
      const repo = repoSelect.value;
      const q = (searchInput.value || '').toLowerCase();

      const lineages = (DATA.spec_lineages || []).filter(l => {
        if (repo !== 'ALL' && l.repository_name !== repo) return false;
        if (!q) return true;
        return JSON.stringify(l).toLowerCase().includes(q);
      });

      const runs = lineages.flatMap(l => l.runs || []);
      const totalSpecs = lineages.length;
      const ftrSpecs = lineages.filter(l => l.first_time_right).length;
      const offered = lineages.reduce((a, l) => a + (l.suggestions_offered || 0), 0);
      const rejected = lineages.reduce((a, l) => a + (l.suggestions_rejected || 0), 0);
      const planRevs = lineages.reduce((a, l) => a + (l.plan_revisions || 0), 0);
      const refinements = lineages.reduce((a, l) => a + (l.refinement_iterations || 0), 0);
      const postBugs = lineages.reduce((a, l) => a + (l.post_delivery_bugfixes || 0), 0);
      const totalTasks = runs.reduce((a, r) => a + (r.total_tasks || 0), 0);
      const firstPassTasks = runs.reduce((a, r) => a + (r.first_pass_tasks || 0), 0);
      const humanChurnSpecs = lineages.filter(l => (l.human_modified_files || []).length > 0).length;

      document.getElementById('kpiGrid').innerHTML = `
        <div class="kpi-card">
          <div class="kpi-label">Stories / Specs (First-Time-Right)</div>
          <div class="kpi-value" style="color: var(--success)">${ftrSpecs} / ${totalSpecs}</div>
          <div class="kpi-sub">${totalSpecs ? pct(ftrSpecs / totalSpecs) : '0%'} sem precisar de re-trabalho ou fix</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Taxa de Recusa de Sugestões IA</div>
          <div class="kpi-value" style="color: ${rejected > 0 ? 'var(--warning)' : 'var(--primary)'}">${offered ? pct(rejected / offered) : '0%'}</div>
          <div class="kpi-sub">${rejected} recusada(s) de ${offered} sugerida(s) | ${planRevs} rev. de plano</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Iterações & Bugs Pós-Spec</div>
          <div class="kpi-value" style="color: ${postBugs > 0 ? 'var(--danger)' : 'var(--text)'}">+${refinements} ref / ${postBugs} bugs</div>
          <div class="kpi-sub">Refinamentos de escopo vs. bugs gerados</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Qualidade Zero-Trust (Inspector)</div>
          <div class="kpi-value" style="color: var(--primary)">${totalTasks ? pct(firstPassTasks / totalTasks) : '100%'}</div>
          <div class="kpi-sub">${firstPassTasks}/${totalTasks} tasks aprovadas de 1ª</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Retrabalho Manual no Git</div>
          <div class="kpi-value" style="color: ${humanChurnSpecs > 0 ? 'var(--warning)' : 'var(--success)'}">${humanChurnSpecs} spec(s)</div>
          <div class="kpi-sub">Specs editadas na mão pelo dev pós-entrega</div>
        </div>
      `;

      const listEl = document.getElementById('lineageList');
      if (!lineages.length) {
        listEl.innerHTML = '<div class="kpi-card">Nenhuma Spec/Run encontrada para o filtro selecionado.</div>';
        return;
      }

      listEl.innerHTML = lineages.map(l => {
        const ftrBadge = l.first_time_right
          ? '<span class="badge badge-ftr">✓ First-Time-Right</span>'
          : '<span class="badge badge-warn">⚡ Teve Iterações / Ajustes</span>';
        const bugBadge = l.post_delivery_bugfixes > 0
          ? `<span class="badge badge-bug">🐞 ${l.post_delivery_bugfixes} Bugfix(es) Pós-Entrega</span>`
          : '';
        const rejBadge = (l.suggestions_rejected > 0 || l.plan_revisions > 0)
          ? `<span class="badge badge-purple">🎙️ Recusas IA: ${l.suggestions_rejected}/${l.suggestions_offered} | Rev. Plano: ${l.plan_revisions}</span>`
          : '';

        const diagItems = (l.diagnostics || []).map(d => `<li>${d}</li>`).join('');

        const runsHtml = (l.runs || []).map((r, idx) => {
          const tasksRows = (r.tasks_detail || []).map(t => `
            <tr>
              <td><code>${t.id}</code> (W${t.wave_number})</td>
              <td>${t.title || ''}</td>
              <td><code>${t.status}</code> (${t.attempts}x)</td>
              <td>${(t.target_files || []).map(f => `<code>${f}</code>`).join(' ')}</td>
            </tr>
          `).join('');

          return `
            <div class="run-item">
              <div class="run-top">
                <span>#${idx + 1} [${r.iteration_type}] ${r.title} (<code>${r.run_id}</code>)</span>
                <div class="badges">
                  <span class="badge badge-mode">Modo: ${r.execution_mode}</span>
                  <span class="badge badge-mode">Tipo: ${r.work_type}</span>
                  <span class="badge ${r.status === 'COMPLETED' ? 'badge-ftr' : 'badge-warn'}">${r.status}</span>
                </div>
              </div>
              <div class="run-meta">
                <strong>Como foi resolvido:</strong> ${r.resolution_summary || 'Ver relatórios da run em .lemmings/runs/'}
                ${(r.human_modified_files || []).length ? `<br/><strong style="color:#fbbf24">✍️ Editado manualmente pelo dev após a run:</strong> ${r.human_modified_files.map(f => `<code>${f}</code>`).join(', ')}` : ''}
              </div>
              ${tasksRows ? `
                <table class="tasks-table">
                  <thead><tr><th>Task</th><th>O que foi feito</th><th>Validação Inspector</th><th>Arquivos Impactados</th></tr></thead>
                  <tbody>${tasksRows}</tbody>
                </table>
              ` : ''}
            </div>
          `;
        }).join('');

        return `
          <div class="lineage-card">
            <div class="lineage-header">
              <div>
                <div style="font-size:1.1rem;font-weight:700">${l.title} <span style="color:var(--muted);font-weight:400;font-size:0.88rem">(${l.repository_name} • Spec: <code>${l.spec_source}</code>)</span></div>
              </div>
              <div class="badges">
                ${ftrBadge}
                ${rejBadge}
                ${bugBadge}
                <span class="badge badge-mode">${l.total_iterations} execução(ões)</span>
              </div>
            </div>
            <div class="diag-box">
              <strong>Diagnóstico do Ciclo de Vida da Spec:</strong>
              <ul>${diagItems}</ul>
            </div>
            <div class="timeline">${runsHtml}</div>
          </div>
        `;
      }).join('');
    }

    repoSelect.addEventListener('change', render);
    searchInput.addEventListener('input', render);
    render();
  </script>
</body>
</html>
"""


def render_dashboard_html(payload: Dict[str, Any]) -> str:
    json_str = json.dumps(payload, ensure_ascii=False)
    return DASHBOARD_HTML_TEMPLATE.replace("__INITIAL_PAYLOAD_JSON__", json_str)


def run_server(workspaces: List[Path], host: str, port: int, open_browser: bool) -> int:
    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/metrics"):
                payload = aggregate_multi_workspace_metrics(workspaces)
                body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            payload = aggregate_multi_workspace_metrics(workspaces)
            html = render_dashboard_html(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = HTTPServer((host, port), DashboardHandler)
    url = f"http://{host}:{port}"
    print(f"[lemmings-dashboard] Dashboard local ativo em: {url}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lemmings Squad Local Developer & Spec Lifecycle Dashboard")
    parser.add_argument("--workspace", default=".", help="Primary repository root path")
    parser.add_argument(
        "--all-workspaces",
        action="store_true",
        help="Also aggregate all local repositories registered in ~/.lemmings/workspaces.json",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP server")
    parser.add_argument("--port", type=int, default=8765, help="Bind port for HTTP server")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--export-html", default=None, help="Export self-contained static HTML dashboard to file and exit")
    parser.add_argument("--json", action="store_true", help="Output aggregated JSON metrics and exit")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    workspaces = discover_all_workspaces(Path(args.workspace), include_registered=args.all_workspaces)
    payload = aggregate_multi_workspace_metrics(workspaces)

    if args.export_html:
        out_path = Path(args.export_html).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_dashboard_html(payload), encoding="utf-8")
        if args.json:
            print(json.dumps({"ok": True, "exported_html": str(out_path), "kpis": payload["kpis"]}, indent=2))
        else:
            print(f"[lemmings-dashboard] Dashboard HTML exportado para: {out_path}")
        return 0

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    return run_server(workspaces, args.host, args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
