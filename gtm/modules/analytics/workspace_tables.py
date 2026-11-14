"""Core tables the Sales and Partnerships analytics read, each showing only the rows of the workspace the request is in.

Companies, people and touches have no workspace column of their own: a company belongs to Partnerships alone when it's
partner-only (``gtm.modules.accounts.partner_only``), and a person or touch follows its company or deal. Campaign rows and
sourcing rows carry a workspace or section. The filter is part of the table, like ``workspace.table`` for deals, so no view can
forget it, and its workspace is bound when the query runs, so one cached statement serves both workspaces. A company both
workspaces work shows in both, as everywhere else.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import String, and_, bindparam, column, func, or_, select
from sqlalchemy import table as sa_table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.expression import ColumnClause, TableClause

from gtm.modules.accounts.partner_only import partner_company_ids, partner_only_ids
from gtm.modules.analytics.tables import deals as scoped_deals
from gtm.platform import workspace


def _ws() -> Any:
    return bindparam("analytics_workspace", callable_=workspace.current, type_=String)


def _by_company(col: Any, *, nullable: bool = False) -> ColumnElement[bool]:
    sales = and_(_ws() == workspace.SALES, col.not_in(partner_only_ids()))
    if nullable:
        sales = and_(_ws() == workspace.SALES, or_(col.is_(None), col.not_in(partner_only_ids())))
    return or_(sales, and_(_ws() == workspace.PARTNER, col.in_(partner_company_ids())))


def _companies(t: Any) -> ColumnElement[bool]:
    return _by_company(t.c.id)


def _contacts(t: Any) -> ColumnElement[bool]:
    return _by_company(t.c.company_id, nullable=True)


def _touches(t: Any) -> ColumnElement[bool]:
    people = sa_table("contacts", column("id", UUID), column("company_id", UUID))
    deals = scoped_deals
    sales = and_(
        _ws() == workspace.SALES,
        or_(t.c.contact_id.is_(None), t.c.contact_id.not_in(select(people.c.id).where(people.c.company_id.in_(partner_only_ids())))),
        or_(t.c.deal_id.is_(None), t.c.deal_id.in_(select(deals.c.id))),
    )  # fmt: skip
    partner = and_(
        _ws() == workspace.PARTNER,
        or_(t.c.contact_id.in_(select(people.c.id).where(people.c.company_id.in_(partner_company_ids()))), t.c.deal_id.in_(select(deals.c.id))),
    )  # fmt: skip
    return or_(sales, partner)


def _carried(t: Any) -> ColumnElement[bool]:
    return t.c.workspace == _ws()


def _of_enrollment(t: Any) -> ColumnElement[bool]:
    enrollments = sa_table("enrollments", column("id", UUID), column("workspace"))
    return t.c.enrollment_id.in_(select(enrollments.c.id).where(enrollments.c.workspace == _ws()))


def _section(t: Any) -> ColumnElement[bool]:
    partner = func.coalesce(t.c.section, "") == "partner"
    return or_(and_(_ws() == workspace.PARTNER, partner), and_(_ws() == workspace.SALES, ~partner))


_RULES: dict[str, Callable[[Any], ColumnElement[bool]]] = {
    "companies": _companies, "contacts": _contacts, "activities": _touches, "enrollments": _carried, "sequences": _carried,
    "outreach_draft": _carried, "tasks": _carried, "sequence_step_runs": _of_enrollment, "sourcing_accounts": _section, "studio_run_log": _section,
}  # fmt: skip


class WorkspaceTable(TableClause):
    """A lightweight Core ``table(...)`` read as a same-named subquery of the current workspace's rows."""

    inherit_cache = True


def table(name: str, *columns: ColumnClause[Any]) -> WorkspaceTable:
    assert name in _RULES, f"{name} has no workspace rule"
    return WorkspaceTable(name, *columns)


@compiles(WorkspaceTable)
def _only_this_workspaces_rows(element: WorkspaceTable, compiler: Any, **kw: Any) -> str:
    if kw.get("iscrud") or not kw.get("asfrom"):
        return str(compiler.visit_table(element, **kw))
    real = sa_table(element.name, *(column(c.name, c.type) for c in element.c))
    rows = select(*real.c).where(_RULES[element.name](real))
    inner = f"({compiler.process(rows, asfrom=False)})"
    aliased = getattr(kw.get("enclosing_alias"), "element", None) is element
    return inner if aliased else f"{inner} AS {compiler.preparer.format_table(element)}"
