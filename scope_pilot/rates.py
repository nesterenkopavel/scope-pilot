"""Rate card loading."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from .models import ROLE_LABELS


class RoleRate(BaseModel):
    cost: float = Field(..., ge=0)
    rate: float = Field(..., gt=0)


class RateCard(BaseModel):
    currency: str = "USD"
    roles: dict[str, RoleRate]


def load_rate_card(path: str | Path) -> RateCard:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    card = RateCard.model_validate(payload)
    unknown = sorted(set(card.roles) - set(ROLE_LABELS))
    if unknown:
        raise ValueError(f"Unknown role(s) in rate card: {', '.join(unknown)}")
    missing = sorted(set(ROLE_LABELS) - set(card.roles))
    if missing:
        raise ValueError(f"Rate card is missing role(s): {', '.join(missing)}")
    for role, rate in card.roles.items():
        if rate.rate < rate.cost:
            raise ValueError(f"Client rate is below cost for role: {role}")
    return card
