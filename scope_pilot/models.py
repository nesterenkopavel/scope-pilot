"""Shared domain models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Role = Literal[
    "brand_strategist",
    "art_director",
    "senior_designer",
    "project_manager",
]

Phase = Literal[
    "research_strategy",
    "visual_identity",
    "guidelines",
    "digital",
]

ROLE_LABELS = {
    "brand_strategist": "Brand Strategist",
    "art_director": "Art Director",
    "senior_designer": "Senior Designer",
    "project_manager": "Project Manager",
}

PHASE_LABELS = {
    "research_strategy": "Research & Strategy",
    "visual_identity": "Visual Identity",
    "guidelines": "Guidelines",
    "digital": "Digital",
}

PHASE_ORDER = [
    "research_strategy",
    "visual_identity",
    "guidelines",
    "digital",
]


class TaskDraft(BaseModel):
    role: Role
    hours: float = Field(..., gt=0, le=400)
    description: str = Field("", max_length=400)


class PhaseDraft(BaseModel):
    phase: Phase
    tasks: list[TaskDraft] = Field(..., min_length=1)


class BriefDecomposition(BaseModel):
    summary: str = Field(..., min_length=10, max_length=1200)
    phases: list[PhaseDraft] = Field(..., min_length=1)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class Task(BaseModel):
    phase: Phase
    role: Role
    hours: float
    description: str = ""


class PhaseSummary(BaseModel):
    phase: Phase
    hours: float
    cost: float
    price: float
    share_pct: float


class Estimate(BaseModel):
    project: str
    summary: str
    tasks: list[Task]
    phase_totals: list[PhaseSummary]
    risks: list[str]
    assumptions: list[str]
    total_hours: float
    total_cost: float
    total_price: float
    budget: float
    currency: str
    margin_at_price_pct: float
    margin_at_budget_pct: float


class PhaseStatus(BaseModel):
    phase: Phase
    planned_hours: float
    actual_hours: float
    planned_cost: float
    actual_cost: float
    burn_pct: float


class ProjectStatus(BaseModel):
    project_id: str
    name: str
    client: str
    currency: str
    budget: float
    planned_hours: float
    actual_hours: float
    planned_cost: float
    actual_cost: float
    burn_pct: float
    projected_final_cost: float
    projected_margin_pct: float
    phases: list[PhaseStatus]
    entries: int


def phase_sort_key(phase: str) -> tuple[int, str]:
    try:
        return PHASE_ORDER.index(phase), phase
    except ValueError:
        return len(PHASE_ORDER), phase
