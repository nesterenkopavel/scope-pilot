# scope-pilot

Detailed brief decomposition and team utilization tracking for creative and
branding teams. It turns an ambiguous client brief into a phased scope with role
hours, risks, and assumptions, then tracks logged time against that plan and
shows the burn rate and projected margin in real time.

The estimator uses an OpenAI-compatible model (xAI `grok-3` / `grok-3-mini` by
default) to decompose the brief. The tracker is deterministic: SQLite for
projects and time entries, a rate card for cost, and explicit formulas for burn
and margin.

Use scope-pilot when the brief is still ambiguous and the team needs a detailed,
reviewable plan plus ongoing tracking of actual hours. For a fast,
catalog-based number in a presale or tender response, use
[presale-estimator](https://github.com/nesterenkopavel/presale-estimator).

## The problem

A creative project usually has two disconnected truths:

* the **estimate** lives in a proposal spreadsheet and is never updated;
* the **actual time** lives in a tracker and is reviewed too late.

By the time someone compares them, the margin is already lost. `scope-pilot`
keeps the plan and the actuals in one database, so the comparison is immediate.
It also makes the decomposition reviewable: the model proposes phases, roles,
hours, risks, and assumptions, and a producer edits the scope before it is sent.

## Architecture

```text
 client brief (text)
          │
          ▼
 ┌─────────────────────┐
 │ GrokDecomposer      │  structured output:
 │ xAI / OpenAI API    │  phases, tasks, risks, assumptions
 └──────────┬──────────┘
            │
            ▼
 ┌─────────────────────┐      ┌─────────────────────┐
 │ economics.py        │─────▶│ SQLite store        │
 │ hours × rate card   │      │ projects            │
 │ cost / price / margin│     │ estimates           │
 └──────────┬──────────┘      │ time_entries        │
            │                 └──────────┬──────────┘
            │                            │
            ▼                            ▼
 ┌─────────────────────┐      ┌─────────────────────┐
 │ CLI                 │      │ FastAPI dashboard   │
 │ estimate/log/status │      │ burn, phases, log   │
 └─────────────────────┘      └─────────────────────┘
```

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Create a project and save the estimate. Offline mode needs no API key.
scope-pilot estimate examples/brief-rebrand.md \
  --name "Example Retail rebrand" \
  --client "Example Retail" \
  --budget 62000 \
  --offline \
  --out out/rebrand

# The command prints a project id. Use it below.
scope-pilot log <project-id> \
  --phase visual_identity \
  --role senior_designer \
  --hours 6 \
  --note "Identity exploration"

scope-pilot status <project-id>
scope-pilot report <project-id> --out out/rebrand/status.md
scope-pilot serve
```

Open `http://127.0.0.1:8000` for the dashboard. The database defaults to
`data/scope-pilot.sqlite`; pass `--db` to use another file.

## Sample Output

```text
$ scope-pilot estimate examples/brief-rebrand.md --name "Example Retail rebrand" \
    --client "Example Retail" --budget 62000 --offline --out out/rebrand
Summary:  A phased brand engagement covering research and strategy, visual identity, guidelines, and digital applications.
Hours:    284
Cost:     USD 13,228.00
Price:    USD 31,430.00
Budget:   USD 62,000.00
Margin:   78.7% at budget

Scope risks:
  - The brief does not state the number of included revision rounds.
  - Stakeholder availability for reviews can extend the timeline.
  - Third-party fonts, photography, and licensing are not itemized.
  - Print specifications and dieline ownership must be confirmed before production.

Project ID: example-retail-rebrand-f15e99
Output:     out/rebrand
```

After logging six hours of senior designer time, `status` compares the plan with
actuals:

```text
$ scope-pilot status example-retail-rebrand-f15e99
Project:  Example Retail rebrand (example-retail-rebrand-f15e99)
Client:   Example Retail
Budget:   USD 62,000.00
Planned:  284 h / USD 13,228.00
Actual:   6 h / USD 252.00
Burn:     0.4%
Forecast: 78.7% projected margin

Phases:
  Research & Strategy       0.0 / 30.0    h    0.0% burn
  Visual Identity           6.0 / 144.0   h    3.8% burn
  Guidelines                0.0 / 48.0    h    0.0% burn
  Digital                   0.0 / 62.0    h    0.0% burn
```

The suffix in the project id is generated per project; copy the id printed by
your own `estimate` run.

## Connecting xAI / Grok

```bash
cp .env.example .env
export XAI_API_KEY="replace-with-your-key"
export XAI_BASE_URL="https://api.x.ai/v1"
export XAI_MODEL="grok-3-mini"
```

Run `estimate` without `--offline`. The client requests structured output with a
JSON Schema, validates it with Pydantic, and only then calculates the estimate.
If the endpoint rejects `response_format`, it falls back to JSON object mode.

The model never sets prices. It returns phases, role hours, risks, and
assumptions. `economics.py` applies the rate card and the budget.

## Estimate command

```bash
scope-pilot estimate brief.md \
  --name "Project name" \
  --client "Example Client" \
  --budget 45000 \
  --rates data/rates.json \
  --db data/scope-pilot.sqlite \
  --out out/project
```

Output:

* a saved project and estimate in SQLite;
* a printed summary with hours, cost, price, budget margin, and scope risks;
* optional `estimate.md` and `estimate.json` in the output directory.

Use `--no-save` to preview an estimate without creating a project.

## Time tracking

```bash
scope-pilot log <project-id> \
  --phase research_strategy \
  --role brand_strategist \
  --hours 4 \
  --note "Stakeholder interview"
```

Phases: `research_strategy`, `visual_identity`, `guidelines`, `digital`.
Roles: `brand_strategist`, `art_director`, `senior_designer`, `project_manager`.

The tracker computes:

```text
actual_cost       = Σ(logged hours × role cost)
burn_pct          = actual_cost / budget
projected_final   = actual_cost + max(planned_cost - actual_cost, 0)
projected_margin  = (budget - projected_final) / budget
```

If actual cost is already above the plan, the forecast does not assume the
remaining plan will be delivered for free. It projects the higher of actual and
planned cost.

## Web dashboard

`scope-pilot serve` starts FastAPI with:

* a project list with budget, actual/planned hours, burn bar, and forecast
  margin;
* a project detail page with phase burn, the planned scope, risks, and the full
  time log;
* a log-time form that posts to `POST /api/projects/{id}/time`;
* JSON endpoints at `GET /api/projects` and `GET /api/projects/{id}`.

The UI is server-rendered HTML with inline CSS and a small fetch call. No
frontend build step, no external assets.

## Rate card

```json
{
  "currency": "USD",
  "roles": {
    "brand_strategist": { "cost": 55, "rate": 130 },
    "art_director": { "cost": 60, "rate": 145 },
    "senior_designer": { "cost": 42, "rate": 100 },
    "project_manager": { "cost": 38, "rate": 85 }
  }
}
```

`cost` is internal hourly cost; `rate` is the client-facing hourly rate. A rate
below cost is rejected. Change the file to match your team, not the code.

## Database

SQLite tables:

| Table | Purpose |
| --- | --- |
| `projects` | Name, client, budget, currency, creation time. |
| `estimates` | Full estimate JSON plus total hours, cost, and price. |
| `time_entries` | Phase, role, hours, note, timestamp. |

The database is a single local file. Back it up like any other project
artifact; it is ignored by git by default.

## Project layout

```text
scope_pilot/
  models.py      roles, phases, decomposition, estimate, status
  client.py      xAI adapter, structured output fallback, demo decomposer
  rates.py       rate card loading and validation
  economics.py   estimate math, burn, margin forecast
  store.py       SQLite schema and queries
  report.py      Markdown project report
  web.py         FastAPI dashboard
  cli.py         estimate / log / status / report / serve
data/rates.json
examples/        fictional brief and generated outputs
tests/
```

## Design decisions

* **The model scopes, the code prices.** A model can propose hours, but it
  cannot change the rate card or the margin formula.
* **The plan is saved with the project.** The original estimate stays available
  after edits, so the forecast has a stable baseline.
* **Actual cost uses internal cost, not client rate.** Burn is a delivery
  metric, not a revenue metric.
* **SQLite is enough for one producer.** The schema is portable to PostgreSQL
  when the team grows.
* **The demo decomposer is deterministic.** Tests, examples, and screenshots do
  not depend on a model or a key.

## Limitations

* The estimator proposes hours; it does not allocate named people or check
  availability.
* No invoicing, taxes, or currency conversion.
* Time entries are logged manually; there is no timer or integration with a
  timesheet system.
* The dashboard is a single-user local tool. Add authentication before exposing
  it on a network.

## License

MIT. See `LICENSE`.
