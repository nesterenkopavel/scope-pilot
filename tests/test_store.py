from __future__ import annotations

import asyncio

import pytest

from scope_pilot.client import DemoDecomposer
from scope_pilot.economics import build_estimate
from scope_pilot.rates import load_rate_card
from scope_pilot.store import (
    create_project,
    get_estimate,
    get_project,
    list_entries,
    list_projects,
    log_time,
    project_status,
    save_estimate,
)


@pytest.fixture
def rate_card():
    return load_rate_card("data/rates.json")


@pytest.fixture
def estimate(rate_card):
    decomposition = asyncio.run(DemoDecomposer().decompose("A rebrand with a website"))
    return build_estimate("Example rebrand", decomposition, rate_card, 62000)


def test_create_and_fetch_project(tmp_path):
    db = tmp_path / "scope.sqlite"
    project = create_project(
        db,
        name="Example rebrand",
        client="Example Retail",
        budget=62000,
        project_id="example-rebrand",
    )
    assert project["id"] == "example-rebrand"
    assert get_project(db, "example-rebrand")["name"] == "Example rebrand"
    assert len(list_projects(db)) == 1


def test_save_and_load_estimate(tmp_path, estimate):
    db = tmp_path / "scope.sqlite"
    create_project(
        db, name="Example rebrand", client="Example Retail", budget=62000,
        project_id="example-rebrand",
    )
    save_estimate(db, "example-rebrand", estimate)
    loaded = get_estimate(db, "example-rebrand")
    assert loaded.total_hours == estimate.total_hours
    assert loaded.total_price == estimate.total_price


def test_log_time_and_project_status(tmp_path, estimate, rate_card):
    db = tmp_path / "scope.sqlite"
    create_project(
        db, name="Example rebrand", client="Example Retail", budget=62000,
        project_id="example-rebrand",
    )
    save_estimate(db, "example-rebrand", estimate)
    entry = log_time(
        db,
        project_id="example-rebrand",
        phase="visual_identity",
        role="senior_designer",
        hours=6,
        note="Identity exploration",
        logged_at="2026-01-10T09:00:00+00:00",
    )
    assert entry["hours"] == 6
    status = project_status(db, "example-rebrand", rate_card)
    assert status.actual_hours == 6
    assert status.actual_cost == 252
    assert status.entries == 1
    assert len(list_entries(db, "example-rebrand")) == 1


def test_log_time_rejects_unknown_role(tmp_path):
    db = tmp_path / "scope.sqlite"
    create_project(
        db, name="Example", client="Example Retail", budget=1000,
        project_id="example",
    )
    with pytest.raises(ValueError):
        log_time(
            db, project_id="example", phase="digital", role="wizard", hours=2
        )


def test_log_time_rejects_missing_project(tmp_path):
    db = tmp_path / "scope.sqlite"
    with pytest.raises(ValueError):
        log_time(
            db,
            project_id="missing",
            phase="digital",
            role="senior_designer",
            hours=2,
        )
