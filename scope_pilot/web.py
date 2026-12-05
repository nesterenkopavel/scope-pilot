"""Minimal web dashboard for scope-pilot."""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

from .models import PHASE_LABELS, ROLE_LABELS, ProjectStatus
from .rates import load_rate_card
from .store import (
    all_statuses,
    get_estimate,
    get_project,
    init_db,
    list_entries,
    log_time,
    project_status,
)

STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; background: #f5f4f0; color: #171715;
       font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
main { max-width: 1100px; margin: 0 auto; padding: 44px 22px 90px; }
h1 { font-size: 34px; letter-spacing: -0.03em; margin: 0 0 6px; }
h2 { font-size: 20px; margin: 34px 0 12px; }
a { color: #3f37c9; text-decoration: none; }
a:hover { text-decoration: underline; }
.muted { color: #6c6a63; }
.panel { background: #fff; border: 1px solid #ddd9d0; border-radius: 10px; padding: 18px; margin-top: 12px; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-top: 22px; }
.kpi { background: #fff; border: 1px solid #ddd9d0; border-radius: 10px; padding: 14px 16px; }
.kpi b { display: block; font-size: 26px; letter-spacing: -0.02em; }
.kpi span { color: #6c6a63; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td { text-align: left; padding: 8px 9px; border-bottom: 1px solid #eeece5; vertical-align: top; }
thead th { color: #6c6a63; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; }
.bar { height: 8px; background: #ece9e1; border-radius: 99px; overflow: hidden; min-width: 80px; }
.bar span { display: block; height: 100%; background: #4f46e5; }
.bar span.over { background: #b23b2e; }
form { display: flex; gap: 8px; flex-wrap: wrap; align-items: end; }
label { display: flex; flex-direction: column; gap: 4px; font-size: 12px;
        text-transform: uppercase; letter-spacing: 0.05em; color: #6c6a63; }
input, select { border: 1px solid #d8d5cc; border-radius: 8px; background: #fff;
                padding: 9px 10px; font: inherit; color: inherit; }
button { border: 0; border-radius: 8px; background: #171715; color: #fff;
         padding: 10px 15px; font: inherit; font-weight: 600; cursor: pointer; }
.tag { display: inline-block; font-size: 11px; padding: 2px 7px; border-radius: 99px;
       background: #f0eee8; color: #55524b; text-transform: uppercase; letter-spacing: 0.04em; }
@media (max-width: 760px) { .kpis { grid-template-columns: 1fr 1fr; } }
"""


def _e(value: object) -> str:
    return html.escape(str(value or ""))


def _money(currency: str, value: float) -> str:
    return f"{currency} {value:,.2f}"


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title><style>{STYLE}</style></head>
<body><main>{body}</main></body></html>"""


def _burn(value: float) -> str:
    width = min(max(value, 0), 100)
    klass = "over" if value > 100 else ""
    return f'<div class="bar"><span class="{klass}" style="width:{width:.1f}%"></span></div>'


def _project_rows(statuses: list[ProjectStatus]) -> str:
    if not statuses:
        return '<p class="muted">No projects yet. Create one with the CLI: <code>scope-pilot estimate brief.md --name "Example rebrand" --budget 45000</code></p>'
    rows = []
    for status in statuses:
        rows.append(
            "<tr>"
            f'<td><a href="/projects/{_e(status.project_id)}">{_e(status.name)}</a></td>'
            f"<td>{_e(status.client)}</td>"
            f"<td>{_money(status.currency, status.budget)}</td>"
            f"<td>{status.actual_hours:g} / {status.planned_hours:g} h</td>"
            f"<td>{_burn(status.burn_pct)} {status.burn_pct:.1f}%</td>"
            f"<td>{status.projected_margin_pct:.1f}%</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr><th>Project</th><th>Client</th><th>Budget</th>"
        "<th>Hours</th><th>Burn</th><th>Forecast margin</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _index(statuses: list[ProjectStatus]) -> str:
    total_budget = sum(item.budget for item in statuses)
    total_actual = sum(item.actual_cost for item in statuses)
    total_planned = sum(item.planned_hours for item in statuses)
    total_actual_hours = sum(item.actual_hours for item in statuses)
    body = f"""
    <h1>scope-pilot</h1>
    <p class="muted">Brief-to-scope estimates, logged hours, and margin forecasts.</p>
    <section class="kpis">
      <div class="kpi"><b>{len(statuses)}</b><span>projects</span></div>
      <div class="kpi"><b>{_money("USD", total_budget)}</b><span>total budget</span></div>
      <div class="kpi"><b>{total_actual_hours:g} / {total_planned:g} h</b><span>actual / planned</span></div>
      <div class="kpi"><b>{_money("USD", total_actual)}</b><span>actual cost</span></div>
    </section>
    <h2>Projects</h2>
    <div class="panel">{_project_rows(statuses)}</div>
    """
    return _page("scope-pilot", body)


def _detail(status: ProjectStatus, estimate, entries: list[dict[str, object]]) -> str:
    phase_rows = "".join(
        f"<tr><td>{_e(PHASE_LABELS.get(phase.phase, phase.phase))}</td>"
        f"<td>{phase.planned_hours:g}</td><td>{phase.actual_hours:g}</td>"
        f"<td>{_money(status.currency, phase.planned_cost)}</td>"
        f"<td>{_money(status.currency, phase.actual_cost)}</td>"
        f"<td>{phase.burn_pct:.1f}%</td></tr>"
        for phase in status.phases
    )
    task_rows = ""
    risks = ""
    if estimate:
        task_rows = "".join(
            f"<tr><td>{_e(PHASE_LABELS.get(task.phase, task.phase))}</td>"
            f"<td>{_e(ROLE_LABELS.get(task.role, task.role))}</td>"
            f"<td>{task.hours:g}</td><td>{_e(task.description)}</td></tr>"
            for task in estimate.tasks
        )
        if estimate.risks:
            risks = "<h2>Scope risks</h2><div class=\"panel\"><ul>" + "".join(
                f"<li>{_e(risk)}</li>" for risk in estimate.risks
            ) + "</ul></div>"

    entry_rows = "".join(
        f"<tr><td>{_e(entry['logged_at'])}</td>"
        f"<td>{_e(PHASE_LABELS.get(str(entry['phase']), entry['phase']))}</td>"
        f"<td>{_e(ROLE_LABELS.get(str(entry['role']), entry['role']))}</td>"
        f"<td>{float(entry['hours']):g}</td><td>{_e(entry.get('note', ''))}</td></tr>"
        for entry in entries
    )

    phase_options = "".join(
        f'<option value="{_e(key)}">{_e(label)}</option>'
        for key, label in PHASE_LABELS.items()
    )
    role_options = "".join(
        f'<option value="{_e(key)}">{_e(label)}</option>'
        for key, label in ROLE_LABELS.items()
    )

    body = f"""
    <p><a href="/">All projects</a></p>
    <h1>{_e(status.name)}</h1>
    <p class="muted">{_e(status.client)} · {_e(status.project_id)}</p>
    <section class="kpis">
      <div class="kpi"><b>{_money(status.currency, status.budget)}</b><span>budget</span></div>
      <div class="kpi"><b>{status.actual_hours:g} / {status.planned_hours:g} h</b><span>actual / planned</span></div>
      <div class="kpi"><b>{status.burn_pct:.1f}%</b><span>budget burn</span></div>
      <div class="kpi"><b>{status.projected_margin_pct:.1f}%</b><span>forecast margin</span></div>
    </section>

    <h2>Phases</h2>
    <div class="panel"><table><thead><tr><th>Phase</th><th>Planned h</th>
    <th>Actual h</th><th>Planned cost</th><th>Actual cost</th><th>Burn</th></tr></thead>
    <tbody>{phase_rows}</tbody></table></div>

    <h2>Log time</h2>
    <div class="panel">
      <form id="log-form">
        <label>Phase<select id="phase">{phase_options}</select></label>
        <label>Role<select id="role">{role_options}</select></label>
        <label>Hours<input id="hours" type="number" min="0.25" step="0.25" value="2"></label>
        <label>Note<input id="note" type="text" placeholder="Design review"></label>
        <button type="submit">Add entry</button>
      </form>
      <p id="log-status" class="muted"></p>
    </div>

    <h2>Time log</h2>
    <div class="panel"><table><thead><tr><th>Date</th><th>Phase</th><th>Role</th>
    <th>Hours</th><th>Note</th></tr></thead><tbody>{entry_rows or '<tr><td colspan="5" class="muted">No time logged yet.</td></tr>'}</tbody></table></div>

    <h2>Planned scope</h2>
    <div class="panel"><table><thead><tr><th>Phase</th><th>Role</th><th>Hours</th>
    <th>Task</th></tr></thead><tbody>{task_rows or '<tr><td colspan="4" class="muted">No estimate saved.</td></tr>'}</tbody></table></div>
    {risks}
    <script>
    document.querySelector("#log-form").addEventListener("submit", async (event) => {{
      event.preventDefault();
      const params = new URLSearchParams({{
        phase: document.querySelector("#phase").value,
        role: document.querySelector("#role").value,
        hours: document.querySelector("#hours").value,
        note: document.querySelector("#note").value
      }});
      const response = await fetch("/api/projects/{_e(status.project_id)}/time?" + params, {{method: "POST"}});
      const status = document.querySelector("#log-status");
      if (response.ok) {{
        status.textContent = "Entry saved. Reloading...";
        window.location.reload();
      }} else {{
        const body = await response.json();
        status.textContent = body.detail || "Could not save the entry.";
      }}
    }});
    </script>
    """
    return _page(status.name, body)


def create_app(db_path: str, rates_path: str) -> FastAPI:
    rate_card = load_rate_card(rates_path)
    init_db(db_path)

    app = FastAPI(title="scope-pilot", version="0.1.0")
    app.state.db_path = db_path
    app.state.rate_card = rate_card

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        return _index(all_statuses(db_path, rate_card))

    @app.get("/projects/{project_id}", response_class=HTMLResponse)
    async def detail(project_id: str):
        if not get_project(db_path, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        status = project_status(db_path, project_id, rate_card)
        return _detail(
            status,
            get_estimate(db_path, project_id),
            list_entries(db_path, project_id),
        )

    @app.get("/api/projects")
    async def api_projects():
        return [status.model_dump() for status in all_statuses(db_path, rate_card)]

    @app.get("/api/projects/{project_id}")
    async def api_project(project_id: str):
        if not get_project(db_path, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        return project_status(db_path, project_id, rate_card).model_dump()

    @app.post("/api/projects/{project_id}/time")
    async def add_time(
        project_id: str,
        phase: str = Query(...),
        role: str = Query(...),
        hours: float = Query(..., gt=0),
        note: str = Query(""),
    ):
        if not get_project(db_path, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        try:
            entry = log_time(
                db_path,
                project_id=project_id,
                phase=phase,
                role=role,
                hours=hours,
                note=note,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))
        return {"ok": True, "entry": entry}

    return app
