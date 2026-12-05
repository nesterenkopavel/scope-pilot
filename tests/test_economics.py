from __future__ import annotations

import asyncio

import pytest

from scope_pilot.client import DemoDecomposer
from scope_pilot.economics import build_estimate, forecast
from scope_pilot.rates import load_rate_card


@pytest.fixture
def rate_card():
    return load_rate_card("data/rates.json")


def decomposition():
    return asyncio.run(DemoDecomposer().decompose("A rebrand with a website and packaging"))


def test_build_estimate_computes_totals(rate_card):
    estimate = build_estimate("Example rebrand", decomposition(), rate_card, 62000)
    assert estimate.project == "Example rebrand"
    assert estimate.total_hours > 0
    assert estimate.total_cost > 0
    assert estimate.total_price > estimate.total_cost
    assert estimate.margin_at_budget_pct > 0
    assert [phase.phase for phase in estimate.phase_totals] == [
        "research_strategy",
        "visual_identity",
        "guidelines",
        "digital",
    ]
    assert round(sum(phase.hours for phase in estimate.phase_totals), 2) == estimate.total_hours


def test_budget_must_be_positive(rate_card):
    with pytest.raises(ValueError):
        build_estimate("Bad", decomposition(), rate_card, 0)


def test_forecast_without_entries_uses_plan(rate_card):
    estimate = build_estimate("Example rebrand", decomposition(), rate_card, 62000)
    status = forecast(
        project_id="p1",
        name="Example rebrand",
        client="Example Retail",
        budget=62000,
        currency="USD",
        estimate=estimate,
        entries=[],
        rate_card=rate_card,
    )
    assert status.actual_hours == 0
    assert status.actual_cost == 0
    assert status.projected_final_cost == estimate.total_cost
    assert status.projected_margin_pct == estimate.margin_at_budget_pct


def test_forecast_tracks_burn_by_phase(rate_card):
    estimate = build_estimate("Example rebrand", decomposition(), rate_card, 62000)
    entries = [
        {"phase": "visual_identity", "role": "senior_designer", "hours": 10},
        {"phase": "visual_identity", "role": "art_director", "hours": 2},
    ]
    status = forecast(
        project_id="p1",
        name="Example rebrand",
        client="Example Retail",
        budget=62000,
        currency="USD",
        estimate=estimate,
        entries=entries,
        rate_card=rate_card,
    )
    assert status.actual_hours == 12
    assert status.actual_cost == 10 * 42 + 2 * 60
    visual = next(phase for phase in status.phases if phase.phase == "visual_identity")
    assert visual.actual_hours == 12
    assert visual.burn_pct > 0
