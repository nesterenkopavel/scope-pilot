"""Project economics: planned estimate, actual burn, and margin forecast."""

from __future__ import annotations

from typing import Optional

from .models import (
    BriefDecomposition,
    Estimate,
    PHASE_LABELS,
    PhaseStatus,
    PhaseSummary,
    ProjectStatus,
    Task,
    phase_sort_key,
)
from .rates import RateCard


def _money(value: float) -> float:
    return round(value, 2)


def _pct(part: float, whole: float) -> float:
    return round(part / whole * 100, 2) if whole else 0.0


def build_estimate(
    project: str,
    decomposition: BriefDecomposition,
    rate_card: RateCard,
    budget: float,
) -> Estimate:
    if budget <= 0:
        raise ValueError("Budget must be positive")

    tasks: list[Task] = []
    for phase in decomposition.phases:
        for draft in phase.tasks:
            tasks.append(
                Task(
                    phase=phase.phase,
                    role=draft.role,
                    hours=round(draft.hours, 2),
                    description=draft.description,
                )
            )
    if not tasks:
        raise ValueError("The brief produced no tasks")

    phase_hours: dict[str, float] = {}
    phase_cost: dict[str, float] = {}
    phase_price: dict[str, float] = {}
    total_hours = 0.0
    total_cost = 0.0
    total_price = 0.0
    for task in tasks:
        rate = rate_card.roles[task.role]
        cost = task.hours * rate.cost
        price = task.hours * rate.rate
        total_hours += task.hours
        total_cost += cost
        total_price += price
        phase_hours[task.phase] = phase_hours.get(task.phase, 0.0) + task.hours
        phase_cost[task.phase] = phase_cost.get(task.phase, 0.0) + cost
        phase_price[task.phase] = phase_price.get(task.phase, 0.0) + price

    total_hours = round(total_hours, 2)
    total_cost = _money(total_cost)
    total_price = _money(total_price)
    phase_totals = [
        PhaseSummary(
            phase=phase,
            hours=round(phase_hours[phase], 2),
            cost=_money(phase_cost[phase]),
            price=_money(phase_price[phase]),
            share_pct=_pct(phase_hours[phase], total_hours),
        )
        for phase in sorted(phase_hours, key=phase_sort_key)
    ]

    return Estimate(
        project=project,
        summary=decomposition.summary,
        tasks=tasks,
        phase_totals=phase_totals,
        risks=decomposition.risks,
        assumptions=decomposition.assumptions,
        total_hours=total_hours,
        total_cost=total_cost,
        total_price=total_price,
        budget=_money(budget),
        currency=rate_card.currency,
        margin_at_price_pct=_pct(total_price - total_cost, total_price),
        margin_at_budget_pct=_pct(budget - total_cost, budget),
    )


def forecast(
    *,
    project_id: str,
    name: str,
    client: str,
    budget: float,
    currency: str,
    estimate: Optional[Estimate],
    entries: list[dict[str, object]],
    rate_card: RateCard,
) -> ProjectStatus:
    planned_hours = estimate.total_hours if estimate else 0.0
    planned_cost = estimate.total_cost if estimate else 0.0

    planned_by_phase: dict[str, float] = {}
    planned_cost_by_phase: dict[str, float] = {}
    if estimate:
        for task in estimate.tasks:
            planned_by_phase[task.phase] = (
                planned_by_phase.get(task.phase, 0.0) + task.hours
            )
            planned_cost_by_phase[task.phase] = (
                planned_cost_by_phase.get(task.phase, 0.0)
                + task.hours * rate_card.roles[task.role].cost
            )

    actual_hours = 0.0
    actual_cost = 0.0
    actual_by_phase: dict[str, float] = {}
    actual_cost_by_phase: dict[str, float] = {}
    for entry in entries:
        phase = str(entry["phase"])
        role = str(entry["role"])
        hours = float(entry["hours"])
        cost = hours * rate_card.roles[role].cost
        actual_hours += hours
        actual_cost += cost
        actual_by_phase[phase] = actual_by_phase.get(phase, 0.0) + hours
        actual_cost_by_phase[phase] = actual_cost_by_phase.get(phase, 0.0) + cost

    actual_hours = round(actual_hours, 2)
    actual_cost = _money(actual_cost)
    phases = sorted(
        set(planned_by_phase) | set(actual_by_phase),
        key=phase_sort_key,
    )
    phase_status = [
        PhaseStatus(
            phase=phase,
            planned_hours=round(planned_by_phase.get(phase, 0.0), 2),
            actual_hours=round(actual_by_phase.get(phase, 0.0), 2),
            planned_cost=_money(planned_cost_by_phase.get(phase, 0.0)),
            actual_cost=_money(actual_cost_by_phase.get(phase, 0.0)),
            burn_pct=_pct(
                actual_cost_by_phase.get(phase, 0.0),
                planned_cost_by_phase.get(phase, 0.0),
            ),
        )
        for phase in phases
    ]

    projected_final_cost = _money(actual_cost + max(planned_cost - actual_cost, 0.0))
    return ProjectStatus(
        project_id=project_id,
        name=name,
        client=client,
        currency=currency,
        budget=_money(budget),
        planned_hours=round(planned_hours, 2),
        actual_hours=actual_hours,
        planned_cost=_money(planned_cost),
        actual_cost=actual_cost,
        burn_pct=_pct(actual_cost, budget),
        projected_final_cost=projected_final_cost,
        projected_margin_pct=_pct(budget - projected_final_cost, budget),
        phases=phase_status,
        entries=len(entries),
    )


def phase_label(phase: str) -> str:
    return PHASE_LABELS.get(phase, phase)
