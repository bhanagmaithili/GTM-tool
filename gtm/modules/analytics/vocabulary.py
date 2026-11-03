"""Geography buckets, stage order and what counts as won or lost, shared by every analytics view."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import partner_stages
from gtm.modules.deals import stages as pipeline
from gtm.modules.deals.vocabulary import ENTITY as DEAL
from gtm.platform import workspace
from gtm.platform.picklists import options, with_flag

WON = "closed_won"
QUALIFIED = "qualified_lead"
# Deals before this stage are leads being re-worked: no meeting is expected yet.
DEMO_SCHEDULED = "demo_scheduled"

# The day the ClickUp import ran: deals created then carry it as their created date, whenever they really began.
IMPORT_DAY = date(2026, 2, 20)
# Training simulations name their deals this way; they're nobody's numbers.
TEST_DEAL_PREFIX = "[test]"

# The classic analytics' buckets (app/api/v1/endpoints/analytics.py, _normalize_geography_key).
_AMERICA = {"america", "us", "usa", "united states", "united states of america", "na", "north america", "americas", "latam", "latin america", "canada", "mexico"}
AMERICA, REST, UNASSIGNED = "America", "Rest of the World", "Unassigned"


def geography_of(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if not raw or raw == "unassigned":
        return UNASSIGNED
    return AMERICA if raw in _AMERICA else REST


def is_test_deal(name: str | None) -> bool:
    return (name or "").strip().lower().startswith(TEST_DEAL_PREFIX)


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
    # Open stages before the sales motion starts: leads being re-worked and marketing's. Being worked, not pipeline.
    early: tuple[str, ...] = ()

    def rank(self, stage: str | None) -> int:
        """Where a stage sits in the sales motion; exits rank nowhere (-1), won ranks last."""
        if stage == WON:
            return len(self.order)
        return self.order.index(stage) if stage in self.order else -1

    def label(self, stage: str | None) -> str:
        return self.labels.get(stage or "", (stage or "").replace("_", " ").title())

    @property
    def open(self) -> tuple[str, ...]:
        return (*self.early, *self.demo, *self.qualified)

    @property
    def demo(self) -> tuple[str, ...]:
        """Open stages from the first meeting up to Qualified."""
        return tuple(stage for stage in self.order if self.rank(DEMO_SCHEDULED) <= self.rank(stage) < self.rank(QUALIFIED))

    @property
    def qualified(self) -> tuple[str, ...]:
        """Open stages from Qualified on: what the sales plan counts as pipeline."""
        return tuple(stage for stage in self.order if self.rank(stage) >= self.rank(QUALIFIED))


def _early_stages(settings) -> tuple[str, ...]:
    """Open stages before the first meeting, whether or not the workspace counts them in its funnel."""
    order = list(settings.funnel.get("active") or ())
    before = order[: order.index(DEMO_SCHEDULED)] if DEMO_SCHEDULED in order else []
    return tuple(stage.id for stage in settings.stages if stage.group == "active" and (stage.id in before or stage.id not in order))


async def load_stages(session: AsyncSession) -> Stages:
    settings = await pipeline.load(session)
    # One rules list serves both pipelines: the workspace's own stages only (spec 46.5).
    rules = await partner_stages.own_rules(session, await options(session, DEAL, "stage_rules"), workspace.current(session))
    return Stages(
        order=tuple(settings.funnel.get("active") or ()),
        labels={stage.id: stage.label for stage in settings.stages},
        lost=with_flag(rules, "counts_as_lost"),
        lost_after_qualified=with_flag(rules, "lost_after_qualified"),
        dated=with_flag(rules, "shows_close_date"),
        early=_early_stages(settings),
    )
