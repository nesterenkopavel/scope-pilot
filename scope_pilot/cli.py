"""Command-line interface for scope-pilot."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from .client import create_decomposer
from .economics import build_estimate
from .models import PHASE_LABELS, ROLE_LABELS
from .rates import load_rate_card
from .report import to_markdown
from .store import (
    create_project,
    get_estimate,
    list_entries,
    log_time,
    project_status,
    save_estimate,
)

DEFAULT_DB = "data/scope-pilot.sqlite"
DEFAULT_RATES = "data/rates.json"


def _db(args: argparse.Namespace) -> str:
    return args.db or os.getenv("SCOPE_PILOT_DB", DEFAULT_DB)


def _rates(args: argparse.Namespace):
    return load_rate_card(args.rates or os.getenv("SCOPE_PILOT_RATES", DEFAULT_RATES))


def _print_status(status) -> None:
    print(f"Project:  {status.name} ({status.project_id})")
    print(f"Client:   {status.client}")
    print(f"Budget:   {status.currency} {status.budget:,.2f}")
    print(f"Planned:  {status.planned_hours:g} h / {status.currency} {status.planned_cost:,.2f}")
    print(f"Actual:   {status.actual_hours:g} h / {status.currency} {status.actual_cost:,.2f}")
    print(f"Burn:     {status.burn_pct:.1f}%")
    print(f"Forecast: {status.projected_margin_pct:.1f}% projected margin")
    if status.phases:
        print("\nPhases:")
        for phase in status.phases:
            print(
                f"  {PHASE_LABELS.get(phase.phase, phase.phase):22}"
                f"{phase.actual_hours:>7.1f} / {phase.planned_hours:<7.1f} h"
                f"{phase.burn_pct:>7.1f}% burn"
            )


async def _estimate(args: argparse.Namespace) -> int:
    brief = Path(args.brief).read_text(encoding="utf-8")
    rate_card = _rates(args)
    decomposer = create_decomposer(offline=args.offline)
    decomposition = await decomposer.decompose(brief)
    estimate = build_estimate(args.name, decomposition, rate_card, args.budget)

    project_id = None
    if not args.no_save:
        project = create_project(
            _db(args),
            name=args.name,
            client=args.client,
            budget=args.budget,
            currency=rate_card.currency,
        )
        project_id = str(project["id"])
        save_estimate(_db(args), project_id, estimate)

    print(f"Summary:  {estimate.summary}")
    print(f"Hours:    {estimate.total_hours:g}")
    print(f"Cost:     {estimate.currency} {estimate.total_cost:,.2f}")
    print(f"Price:    {estimate.currency} {estimate.total_price:,.2f}")
    print(f"Budget:   {estimate.currency} {estimate.budget:,.2f}")
    print(f"Margin:   {estimate.margin_at_budget_pct:.1f}% at budget")
    if estimate.risks:
        print("\nScope risks:")
        for risk in estimate.risks:
            print(f"  - {risk}")
    if project_id:
        print(f"\nProject ID: {project_id}")

    if args.out:
        output = Path(args.out)
        output.mkdir(parents=True, exist_ok=True)
        (output / "estimate.json").write_text(
            estimate.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        (output / "estimate.md").write_text(
            to_markdown(
                project_status(_db(args), project_id, rate_card)
                if project_id
                else _preview_status(estimate, args.client),
                estimate,
                [],
            ),
            encoding="utf-8",
        )
        print(f"Output:     {output}")
    return 0


def _preview_status(estimate, client: str):
    from .models import PhaseStatus, ProjectStatus

    phases = [
        PhaseStatus(
            phase=total.phase,
            planned_hours=total.hours,
            actual_hours=0.0,
            planned_cost=total.cost,
            actual_cost=0.0,
            burn_pct=0.0,
        )
        for total in estimate.phase_totals
    ]
    return ProjectStatus(
        project_id="preview",
        name=estimate.project,
        client=client,
        currency=estimate.currency,
        budget=estimate.budget,
        planned_hours=estimate.total_hours,
        actual_hours=0,
        planned_cost=estimate.total_cost,
        actual_cost=0,
        burn_pct=0,
        projected_final_cost=estimate.total_cost,
        projected_margin_pct=estimate.margin_at_budget_pct,
        phases=phases,
        entries=0,
    )


def _log(args: argparse.Namespace) -> int:
    log_time(
        _db(args),
        project_id=args.project,
        phase=args.phase,
        role=args.role,
        hours=args.hours,
        note=args.note,
    )
    print(f"Logged {args.hours:g} h for {args.project}.")
    _print_status(project_status(_db(args), args.project, _rates(args)))
    return 0


def _status(args: argparse.Namespace) -> int:
    _print_status(project_status(_db(args), args.project, _rates(args)))
    return 0


def _report(args: argparse.Namespace) -> int:
    rate_card = _rates(args)
    status = project_status(_db(args), args.project, rate_card)
    estimate = get_estimate(_db(args), args.project)
    entries = list_entries(_db(args), args.project)
    markdown = to_markdown(status, estimate, entries)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown, encoding="utf-8")
    json_path = output.with_suffix(".json")
    json_path.write_text(status.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"Report: {output}")
    print(f"Status: {json_path}")
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .web import create_app

    uvicorn.run(
        create_app(
            db_path=_db(args),
            rates_path=args.rates or os.getenv("SCOPE_PILOT_RATES", DEFAULT_RATES),
        ),
        host=args.host or "127.0.0.1",
        port=args.port or 8000,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scope-pilot",
        description="AI brief-to-scope estimation and utilization tracking.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    estimate = subparsers.add_parser("estimate", help="Decompose a brief and save the scope")
    estimate.add_argument("brief", help="Path to a plain-text brief")
    estimate.add_argument("--name", required=True)
    estimate.add_argument("--client", default="Example Client")
    estimate.add_argument("--budget", type=float, required=True)
    estimate.add_argument("--rates", default=DEFAULT_RATES)
    estimate.add_argument("--db", default=DEFAULT_DB)
    estimate.add_argument("--out", help="Optional directory for Markdown and JSON")
    estimate.add_argument("--offline", action="store_true")
    estimate.add_argument("--no-save", action="store_true")
    estimate.set_defaults(func=lambda args: asyncio.run(_estimate(args)))

    log = subparsers.add_parser("log", help="Log hours against a project")
    log.add_argument("project")
    log.add_argument("--phase", required=True, choices=list(PHASE_LABELS))
    log.add_argument("--role", required=True, choices=list(ROLE_LABELS))
    log.add_argument("--hours", type=float, required=True)
    log.add_argument("--note", default="")
    log.add_argument("--rates", default=DEFAULT_RATES)
    log.add_argument("--db", default=DEFAULT_DB)
    log.set_defaults(func=_log)

    status = subparsers.add_parser("status", help="Show burn and margin forecast")
    status.add_argument("project")
    status.add_argument("--rates", default=DEFAULT_RATES)
    status.add_argument("--db", default=DEFAULT_DB)
    status.set_defaults(func=_status)

    report = subparsers.add_parser("report", help="Write a Markdown project report")
    report.add_argument("project")
    report.add_argument("--out", default="out/project-report.md")
    report.add_argument("--rates", default=DEFAULT_RATES)
    report.add_argument("--db", default=DEFAULT_DB)
    report.set_defaults(func=_report)

    serve = subparsers.add_parser("serve", help="Start the web dashboard")
    serve.add_argument("--db", default=DEFAULT_DB)
    serve.add_argument("--rates", default=DEFAULT_RATES)
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
