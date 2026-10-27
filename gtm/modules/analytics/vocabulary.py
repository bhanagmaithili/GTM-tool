"""Geography buckets, stage order and what counts as won or lost, shared by every analytics view."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as pipeline
from gtm.modules.deals.vocabulary import ENTITY as DEAL
from gtm.platform.picklists import options, with_flag

WON = "closed_won"
QUALIFIED = "qualified_lead"
# Deals before this stage are leads being re-worked: no meeting is expected yet.
DEMO_SCHEDULED = "demo_scheduled"

# The classic analytics' buckets (app/api/v1/endpoints/analytics.py, _normalize_geography_key).
_AMERICA = {"america", "us", "usa", "united states", "united states of america", "na", "north america", "americas", "latam", "latin america", "canada", "mexico"}
AMERICA, REST, UNASSIGNED = "America", "Rest of the World", "Unassigned"


def geography_of(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if not raw or raw == "unassigned":
        return UNASSIGNED
    return AMERICA if raw in _AMERICA else REST


def wanted_geographies(values: list[str]) -> set[str]:
    return {geography_of(value) for value in values if value}


@dataclass(frozen=True)
class Stages:
    """The open stages in pipeline order, their labels, the stages that end a deal as lost, and those that expect a close date."""

    order: tuple[str, ...]
    labels: dict[str, str]
    lost: frozenset[str]
    lost_after_qualified: frozenset[str]
    dated: frozenset[str] = frozenset()

    def rank(self, stage: str | None) -> int:
        """Where a stage sits in the sales motion; exits rank nowhere (-1), won ranks last."""
        if stage == WON:
            return len(self.order)
        return self.order.index(stage) if stage in self.order else -1

    def label(self, stage: str | None) -> str:
        return self.labels.get(stage or "", (stage or "").replace("_", " ").title())


async def load_stages(session: AsyncSession) -> Stages:
    settings = await pipeline.load(session)
    rules = await options(session, DEAL, "stage_rules")
    return Stages(
        order=tuple(settings.funnel.get("active") or ()),
        labels={stage.id: stage.label for stage in settings.stages},
        lost=with_flag(rules, "counts_as_lost"),
        lost_after_qualified=with_flag(rules, "lost_after_qualified"),
        dated=with_flag(rules, "shows_close_date"),
    )
