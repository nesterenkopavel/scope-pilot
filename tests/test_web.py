from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from scope_pilot.client import DemoDecomposer
from scope_pilot.economics import build_estimate
from scope_pilot.rates import load_rate_card
from scope_pilot.store import create_project, save_estimate
from scope_pilot.web import create_app


def seed(db_path, rates_path):
    rate_card = load_rate_card(rates_path)
    create_project(
        db_path,
        name="Example rebrand",
        client="Example Retail",
        budget=62000,
        project_id="example-rebrand",
    )
    decomposition = asyncio.run(
        DemoDecomposer().decompose("A rebrand with a website")
    )
    estimate = build_estimate("Example rebrand", decomposition, rate_card, 62000)
    save_estimate(db_path, "example-rebrand", estimate)


def test_index_lists_projects(tmp_path):
    db = str(tmp_path / "scope.sqlite")
    seed(db, "data/rates.json")
    client = TestClient(create_app(db_path=db, rates_path="data/rates.json"))
    page = client.get("/")
    assert page.status_code == 200
    assert "Example rebrand" in page.text
    assert "scope-pilot" in page.text


def test_detail_and_log_time(tmp_path):
    db = str(tmp_path / "scope.sqlite")
    seed(db, "data/rates.json")
    client = TestClient(create_app(db_path=db, rates_path="data/rates.json"))

    detail = client.get("/projects/example-rebrand")
    assert detail.status_code == 200
    assert "Log time" in detail.text

    response = client.post(
        "/api/projects/example-rebrand/time",
        params={
            "phase": "visual_identity",
            "role": "senior_designer",
            "hours": 4,
            "note": "Design review",
        },
    )
    assert response.status_code == 200
    assert response.json()["entry"]["hours"] == 4

    project = client.get("/api/projects/example-rebrand").json()
    assert project["actual_hours"] == 4
    assert project["entries"] == 1


def test_missing_project_returns_404(tmp_path):
    db = str(tmp_path / "scope.sqlite")
    client = TestClient(create_app(db_path=db, rates_path="data/rates.json"))
    assert client.get("/projects/missing").status_code == 404
    assert client.get("/api/projects/missing").status_code == 404
