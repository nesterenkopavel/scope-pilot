"""Brief decomposition clients: xAI / Grok and a deterministic offline demo."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional, Protocol

from .models import (
    BriefDecomposition,
    PHASE_LABELS,
    PhaseDraft,
    ROLE_LABELS,
    TaskDraft,
)

SYSTEM_PROMPT = (
    "You are a creative operations lead who scopes branding and design projects. "
    "Decompose the client brief into four phases, assign realistic hours by role, "
    "and surface scope risks. Do not invent client approvals or fixed prices. "
    "Return only valid JSON matching the requested schema."
)

DECOMPOSITION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "phases": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "phase": {
                        "type": "string",
                        "enum": list(PHASE_LABELS),
                    },
                    "tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "role": {
                                    "type": "string",
                                    "enum": list(ROLE_LABELS),
                                },
                                "hours": {"type": "number"},
                                "description": {"type": "string"},
                            },
                            "required": ["role", "hours", "description"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["phase", "tasks"],
                "additionalProperties": False,
            },
        },
        "risks": {"type": "array", "items": {"type": "string"}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "phases", "risks", "assumptions"],
    "additionalProperties": False,
}


class Decomposer(Protocol):
    async def decompose(self, brief: str) -> BriefDecomposition:
        ...


def _strip_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _schema_unsupported(error: Exception) -> bool:
    message = str(error).lower()
    return any(
        marker in message
        for marker in ("response_format", "json_schema", "structured output")
    )


class GrokDecomposer:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 90.0,
    ):
        from openai import AsyncOpenAI

        key = api_key or os.getenv("XAI_API_KEY")
        if not key:
            raise RuntimeError("Set XAI_API_KEY or use --offline")
        self.model = model or os.getenv("XAI_MODEL", "grok-3-mini")
        self.client = AsyncOpenAI(
            api_key=key,
            base_url=base_url or os.getenv("XAI_BASE_URL", "https://api.x.ai/v1"),
            timeout=timeout,
            max_retries=2,
        )

    def _prompt(self, brief: str) -> str:
        phases = "\n".join(
            f"- {key}: {label}" for key, label in PHASE_LABELS.items()
        )
        roles = "\n".join(f"- {key}: {label}" for key, label in ROLE_LABELS.items())
        return (
            f"Client brief:\n{brief.strip()}\n\n"
            "Phases:\n"
            f"{phases}\n\n"
            "Roles:\n"
            f"{roles}\n\n"
            "Rules:\n"
            "1. Use all four phases, but keep a phase short when the brief does not need it.\n"
            "2. Assign every task to exactly one role with planned hours.\n"
            "3. Separate production from strategy; do not hide design hours in management.\n"
            "4. List scope risks explicitly: missing inputs, revision limits, exclusions, dependencies.\n"
            "5. List assumptions that a producer must confirm before the estimate is sent.\n"
            "6. Keep total hours realistic for the described scope."
        )

    async def _complete(self, brief: str) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self._prompt(brief)},
        ]
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                temperature=0.3,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "brief_decomposition",
                        "schema": DECOMPOSITION_SCHEMA,
                        "strict": True,
                    },
                },
            )
        except Exception as error:
            if not _schema_unsupported(error):
                raise
            response = await self.client.chat.completions.create(
                model=self.model,
                temperature=0.3,
                messages=[
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT + " Return one JSON object.",
                    },
                    {"role": "user", "content": self._prompt(brief)},
                ],
                response_format={"type": "json_object"},
            )
        content = response.choices[0].message.content or ""
        try:
            payload = json.loads(_strip_fence(content))
        except json.JSONDecodeError as error:
            raise RuntimeError("The model did not return valid JSON") from error
        if not isinstance(payload, dict):
            raise RuntimeError("The model returned an unexpected JSON shape")
        return payload

    async def decompose(self, brief: str) -> BriefDecomposition:
        payload = await self._complete(brief)
        try:
            return BriefDecomposition.model_validate(payload)
        except Exception as error:
            raise RuntimeError(f"The decomposition failed validation: {error}") from error


class DemoDecomposer:
    """Deterministic scope used by tests, examples, and offline demos."""

    async def decompose(self, brief: str) -> BriefDecomposition:
        text = brief.lower()
        identity = 1.25 if any(
            word in text for word in ("rebrand", "identity", "logo", "brand system")
        ) else 1.0
        digital = any(
            word in text for word in ("website", "digital", "social", "campaign")
        )
        naming = "naming" in text and not any(
            phrase in text
            for phrase in (
                "naming is not required",
                "no naming",
                "without naming",
                "naming not required",
            )
        )
        packaging = "packaging" in text

        research = [
            TaskDraft(
                role="brand_strategist",
                hours=round(24 * (1.15 if "research" in text else 1.0), 2),
                description="Stakeholder interviews, category review, and positioning synthesis.",
            ),
            TaskDraft(
                role="project_manager",
                hours=6,
                description="Kick-off, interview scheduling, and decision log.",
            ),
        ]
        if naming:
            research.append(
                TaskDraft(
                    role="brand_strategist",
                    hours=16,
                    description="Naming territories, shortlist, and linguistic review.",
                )
            )
            research.append(
                TaskDraft(
                    role="art_director",
                    hours=8,
                    description="Naming territories visual framing and workshop materials.",
                )
            )

        visual = [
            TaskDraft(
                role="art_director",
                hours=round(32 * identity, 2),
                description="Creative direction, two visual routes, and design reviews.",
            ),
            TaskDraft(
                role="senior_designer",
                hours=round(56 * identity, 2),
                description="Identity system, typography, color, layout, and core applications.",
            ),
            TaskDraft(
                role="project_manager",
                hours=10,
                description="Reviews, approvals, and production coordination.",
            ),
        ]
        if packaging:
            visual.append(
                TaskDraft(
                    role="senior_designer",
                    hours=24,
                    description="Packaging adaptation and print production files.",
                )
            )

        guidelines = [
            TaskDraft(
                role="senior_designer",
                hours=32,
                description="Guideline layout, usage rules, and template pages.",
            ),
            TaskDraft(
                role="art_director",
                hours=8,
                description="Creative review and final art direction sign-off.",
            ),
            TaskDraft(
                role="project_manager",
                hours=8,
                description="Asset collection, proofing, and handover.",
            ),
        ]

        digital_tasks = [
            TaskDraft(
                role="senior_designer",
                hours=40 if digital else 20,
                description=(
                    "Responsive UI templates and a component inventory."
                    if digital
                    else "Core digital applications and export templates."
                ),
            ),
            TaskDraft(
                role="art_director",
                hours=14 if digital else 6,
                description="Digital art direction and interaction review.",
            ),
            TaskDraft(
                role="project_manager",
                hours=8,
                description="Dependency tracking and developer handover.",
            ),
        ]

        risks = [
            "The brief does not state the number of included revision rounds.",
            "Stakeholder availability for reviews can extend the timeline.",
            "Third-party fonts, photography, and licensing are not itemized.",
        ]
        if not digital:
            risks.append(
                "No website or campaign production is included; digital hours cover core applications only."
            )
        if packaging:
            risks.append(
                "Print specifications and dieline ownership must be confirmed before production."
            )
        assumptions = [
            "Two consolidated revision rounds per deliverable.",
            "One language and one primary market unless stated otherwise.",
            "The client supplies existing research, product assets, and legal approvals.",
            "Weekly review calls are included in project management hours.",
        ]
        return BriefDecomposition(
            summary=(
                "A phased brand engagement covering research and strategy, visual "
                "identity, guidelines, and digital applications."
            ),
            phases=[
                PhaseDraft(phase="research_strategy", tasks=research),
                PhaseDraft(phase="visual_identity", tasks=visual),
                PhaseDraft(phase="guidelines", tasks=guidelines),
                PhaseDraft(phase="digital", tasks=digital_tasks),
            ],
            risks=risks,
            assumptions=assumptions,
        )


def create_decomposer(offline: bool = False) -> Decomposer:
    if offline:
        return DemoDecomposer()
    return GrokDecomposer()
