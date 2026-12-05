from __future__ import annotations

import asyncio

from scope_pilot.client import DemoDecomposer


def test_demo_covers_all_phases():
    decomposition = asyncio.run(
        DemoDecomposer().decompose("A rebrand with a website and social campaign")
    )
    assert [phase.phase for phase in decomposition.phases] == [
        "research_strategy",
        "visual_identity",
        "guidelines",
        "digital",
    ]
    assert decomposition.summary
    assert decomposition.risks
    assert decomposition.assumptions


def test_naming_adds_strategy_tasks():
    plain = asyncio.run(DemoDecomposer().decompose("A rebrand"))
    naming = asyncio.run(DemoDecomposer().decompose("A rebrand and naming"))
    plain_hours = sum(
        task.hours for phase in plain.phases for task in phase.tasks
    )
    naming_hours = sum(
        task.hours for phase in naming.phases for task in phase.tasks
    )
    assert naming_hours > plain_hours


def test_packaging_adds_risk_and_design_hours():
    plain = asyncio.run(DemoDecomposer().decompose("A rebrand"))
    packaging = asyncio.run(DemoDecomposer().decompose("A rebrand with packaging"))
    assert any("Print specifications" in risk for risk in packaging.risks)
    assert sum(
        task.hours for phase in packaging.phases for task in phase.tasks
    ) > sum(task.hours for phase in plain.phases for task in phase.tasks)
