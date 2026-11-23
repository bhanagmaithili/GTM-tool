"""List filters past the basics: headquarters continent, prospect count, the research verdict, placeholder domains."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Select, column, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.geo import HEADQUARTERS_CONTINENT_LABELS, continent_expr
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import EMPTY, UNRESOLVED_DOMAIN_SUFFIX

if TYPE_CHECKING:
    from gtm.modules.accounts.repo import AccountFilters

_contacts = table("contacts", column("id", UUID), column("company_id", UUID))

# The research's three verdicts (app/services/icp_intelligence.py asks Claude for one of them).
VERDICT_LABELS = {"target": "Target", "watch": "Watch", "exclude": "Exclude"}
CONTINENT_LABELS = HEADQUARTERS_CONTINENT_LABELS


def verdict_expr() -> ColumnElement:
    """The AI research's verdict, else the one in the imported file, lower-cased; NULL when neither has one."""
    signals = AccountRecord.intent_signals
    generated = func.nullif(signals["generated_classification"].astext, "")
    uploaded = func.nullif(signals["uploaded_classification"].astext, "")
    return func.lower(func.coalesce(generated, uploaded))


def researched_expr() -> ColumnElement:
    """The AI research has run: it leaves its full analysis in the cache."""
    return func.coalesce(AccountRecord.enrichment_cache.has_key("icp_analysis"), false())


def prospect_count_expr(account_id: ColumnElement) -> ColumnElement:
    return select(func.count()).select_from(_contacts).where(_contacts.c.company_id == account_id).scalar_subquery()


def _one_of(value: ColumnElement, wanted: tuple[str, ...], empty: ColumnElement) -> ColumnElement:
    real = [v for v in wanted if v != EMPTY]
    return or_(value.in_(real) if real else false(), empty if EMPTY in wanted else false())


def apply_facets(stmt: Select, filters: AccountFilters) -> Select:
    a = AccountRecord
    if filters.assigned_since is not None:
        stmt = stmt.where(a.assigned_at >= filters.assigned_since)
    if filters.continents:
        no_headquarters = or_(a.headquarters.is_(None), a.headquarters == "")
        stmt = stmt.where(_one_of(continent_expr(a.headquarters), filters.continents, no_headquarters))
    if filters.prospects_min is not None or filters.prospects_max is not None:
        count = prospect_count_expr(a.id)
        if filters.prospects_min is not None:
            stmt = stmt.where(count >= filters.prospects_min)
        if filters.prospects_max is not None:
            stmt = stmt.where(count <= filters.prospects_max)
    if filters.verdicts:
        verdict = verdict_expr()
        stmt = stmt.where(_one_of(verdict, filters.verdicts, verdict.is_(None)))
    if filters.researched is not None:
        stmt = stmt.where(researched_expr() if filters.researched else ~researched_expr())
    if filters.domain_unresolved is not None:
        unresolved = a.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX)
        stmt = stmt.where(unresolved if filters.domain_unresolved else ~unresolved)
    return stmt
