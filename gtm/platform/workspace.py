"""Which workspace a request works in, Sales or Partnerships (spec 46.2), and the rows each one sees.

Pages under ``/partners/`` send ``X-Workspace: partner``. The middleware lets that through only for people with
``partner_workspace`` (46.1) and answers 403 to anyone else, before any route runs. Every ORM query in either app then
sees only that workspace's rows of the tables in ``SCOPED_TABLES``, so one sales service serves both workspaces and a
sales page can never show a partner row. No header means Sales, so nothing changes for anyone who never sends one.

A Core read of a scoped table uses ``workspace.table(...)``, which reads only the current workspace's rows wherever it's
used (a test fails on a plain ``table(...)`` of one). Raw SQL isn't covered, so each one on a scoped table filters by hand.

A background job works in Sales unless it calls ``scope(session, "partner")``. An ORM read that must see both workspaces
(a domain lookup, the "Also a sales account" line) passes ``ALL_WORKSPACES`` as execution options, and a Core one uses
``workspace.both_table(...)``, each listed in a test with why.

Rows of the tables in ``CARRIED_TABLES`` (campaigns, their drafts, LinkedIn steps and tasks: 46.4) carry a workspace
too, but no listener filters them: the jobs that send, draft and sync work every row and pick each one's agents by its
own workspace, and suppression looks across both. A page's list keeps to its workspace with ``mine(Model.workspace)``.
A new row takes the session's workspace unless its writer set one from what it belongs to.
"""
from __future__ import annotations

import functools
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, Literal, get_args

import jwt
from fastapi import FastAPI, Request
from fastapi.responses import Response
from sqlalchemy import String, bindparam, column, event, literal_column, select
from sqlalchemy import table as sa_table
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapper, ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.orm.util import LoaderCriteriaOption
from sqlalchemy.sql.expression import ColumnClause, TableClause

from gtm.platform.db import DbSession

Workspace = Literal["sales", "partner", "marketing"]
WORKSPACES: tuple[str, ...] = get_args(Workspace)
SALES: Workspace = "sales"
PARTNER: Workspace = "partner"
MARKETING: Workspace = "marketing"
HEADER = "X-Workspace"
# The capability that opens each workspace besides Sales (which is open to everyone). A new workspace is one more entry.
CAPABILITIES: dict[str, str] = {PARTNER: "partner_workspace", MARKETING: "marketing_workspace"}
# Workspaces people are offered (``workspaces_of``). Marketing's foundation shipped in W0 and opened to people in W1.
OPEN_WORKSPACES: frozenset[str] = frozenset({SALES, PARTNER, MARKETING})
CAPABILITY = CAPABILITIES[PARTNER]  # Partnerships' own; kept for the code that means exactly that
ALL_WORKSPACES: dict[str, Any] = {"all_workspaces": True}
# Tables whose every row belongs to one workspace, by their `workspace` column.
SCOPED_TABLES: frozenset[str] = frozenset({"deals"})

# Tables whose rows carry a workspace that pages filter by hand, with ``mine`` (see above): campaigns and what they make
# (46.4a, migration 260), meetings and the bell (4b, migration 261).
CARRIED_TABLES: frozenset[str] = frozenset({"sequences", "enrollments", "outreach_draft", "engage_item", "tasks", "meetings", "notifications"})
LABELS = {SALES: "Sales", PARTNER: "Partnerships", MARKETING: "Marketing"}

_INFO_KEY = "workspace"
_current: ContextVar[str] = ContextVar("workspace", default=SALES)


def current(session: Any = None) -> Workspace:
    """The session's own workspace if a job set one, else the request's."""
    info = getattr(session, "info", None) if session is not None else None
    chosen = info.get(_INFO_KEY) if isinstance(info, dict) else None
    return chosen if chosen in WORKSPACES else _current.get()  # type: ignore[return-value]


def scope(session: Any, workspace: Workspace) -> None:
    """Make every later query on this session (sync or async), and Core reads in this task, see only ``workspace``.

    A job works in one workspace at a time, so the task's Core reads follow its session.
    """
    session.info[_INFO_KEY] = workspace
    _current.set(workspace)


def mine(column_: Any, session: Any = None) -> Any:
    """A page's filter on a carried table's ``workspace`` column: only the rows of the workspace it's in."""
    return column_ == current(session)


def in_runs_workspace(work: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Builds or takes in a Studio run, ``work(session, run, ...)``, in its own workspace: Partnerships' for a ``partner.*``
    job (46.12), so a partner deal's run reads its deal. Then back to where it was."""

    @functools.wraps(work)
    async def in_its_workspace(session: Any, run: Any, *args: Any, **kwargs: Any) -> Any:
        before = current(session)
        if str(run.job_slot or "").startswith(f"{PARTNER}."):
            scope(session, PARTNER)
        try:
            return await work(session, run, *args, **kwargs)
        finally:
            scope(session, before)

    return in_its_workspace


def workspaces_of(actor: Any) -> list[str]:
    return [SALES, *(name for name, capability in CAPABILITIES.items() if name in OPEN_WORKSPACES and capability in actor.capabilities)]


# Who leads sales opens in Sales even when given Partnerships (46.3, Rakesh 2 Nov).
SALES_LEADS = frozenset({"ceo", "sales_head"})
# Roles whose home is Marketing (W1, Rakesh 15 Nov), when they hold the capability and have made no choice.
MARKETING_ROLES = frozenset({"marketing", "marketing_head"})
# Sales data a request in the Marketing workspace may never change: marketing reads it, it doesn't write it (W1).
SALES_DATA_PREFIXES = (
    "/deals", "/accounts", "/partner-accounts", "/prospects", "/sequences", "/deal-cycle", "/plan",
    # W5: the rep's own working tools (calls, mail, outreach, LinkedIn, sourcing, meetings) are Sales' to act on.
    "/calls", "/calling", "/inbox", "/outreach", "/linkedin-send", "/linkedin-history", "/sourcing", "/sourcing-sources",
    "/prospecting", "/enrichment", "/email-check", "/meetings", "/campaign-timeline",
)
# Sales-only tools a marketing person has no reason to read either (Rakesh's decision 2: they read accounts, prospects and pipelines).
# Accounts and prospects have a rule per record that already lets the marketing role change the records marketing owns (a marketing-origin or shared
# account, a marketing lead) and refuses the rest. The role fence leaves these two to that rule; the Marketing workspace itself stays wholly read-only.
MARKETING_OWN_RECORDS = ("/accounts", "/prospects")
MARKETING_ROLE_NO_WRITE = tuple(prefix for prefix in SALES_DATA_PREFIXES if prefix not in MARKETING_OWN_RECORDS)
MARKETING_NO_READ = ("/sales-review", "/watchtower", "/ownership-health", "/sourcing", "/sourcing-sources", "/reports", "/mailboxes", "/plan")
_READS = frozenset({"GET", "HEAD", "OPTIONS"})


def home_workspace(actor: Any, last: Any, *, given: bool) -> Workspace:
    """Where someone opens: the workspace they last chose, if they still may work there.

    Otherwise someone given Partnerships personally is on the partnerships team and opens there, unless they lead sales.
    Admins hold it by role, to route accounts and leads there, and open in Sales.
    """
    mine = workspaces_of(actor)
    if last in mine:
        return last  # type: ignore[no-any-return]
    # Marketing opens by role: the marketing team (not admins) lands there until they choose otherwise.
    if MARKETING in mine and actor.role in MARKETING_ROLES:
        return MARKETING
    # Only Partnerships opens by a personal grant.
    return PARTNER if given and PARTNER in mine and actor.role not in SALES_LEADS else SALES


async def partnerships_team(session: Any) -> set[uuid.UUID]:
    """Who's on the partnerships team, as home_workspace has it: given Partnerships personally, and not leading sales. Admins hold
    it by role, so they aren't. Used where a feature is for sales reps only (Rakesh 4 Nov: LinkedIn history and Sales Navigator)."""
    from gtm.platform.identity import UserPermissionRecord, UserRecord

    found = await session.execute(
        select(UserRecord.id).join(UserPermissionRecord, UserPermissionRecord.user_id == UserRecord.id)
        .where(UserPermissionRecord.capability == CAPABILITY, UserPermissionRecord.allowed.is_(True), UserRecord.role.not_in(SALES_LEADS))
    )  # fmt: skip
    return set(found.scalars().all())


async def on_partnerships_team(session: Any, user_id: uuid.UUID) -> bool:
    return user_id in await partnerships_team(session)


async def reads_sales_view(request: Request, session: DbSession) -> None:
    """FastAPI dependency for an endpoint that shows Sales data to Marketing (W1), read-only.

    A GET runs this request's reads as the Sales workspace whatever ``X-Workspace`` says, so a marketing page sees the same
    deals and accounts a sales page does. Anything else under the Marketing header is refused (403): marketing never
    writes Sales rows.
    """
    from gtm.platform.errors import Forbidden

    if request.method not in _READS:
        if (request.headers.get(HEADER) or "").strip().lower() == MARKETING:
            raise Forbidden("Marketing can look at Sales and Partnerships but not change them.")
        return
    scope(session, SALES)


async def acts_in_sales(session: DbSession) -> None:
    """FastAPI dependency for the writes Marketing already does on the lead inbox (approve, overturn, import, routing): they
    work on Sales rows, so they run as the Sales workspace whatever ``X-Workspace`` says. Without it a new row made under the
    Marketing header would be tagged Marketing."""
    scope(session, SALES)


def _registries() -> list[Any]:
    from sqlmodel.main import default_registry

    from gtm.platform.db import Base

    return [Base.registry, default_registry]


_found: dict[frozenset[str], tuple[type, ...]] = {}


@event.listens_for(Mapper, "after_mapper_constructed")
def _a_model_was_added(_mapper: Any, _cls: Any) -> None:
    # A worker imports models as it needs them, so the lists are worked out again after any arrives.
    _found.clear()


def _classes_over(tables: frozenset[str]) -> tuple[type, ...]:
    if tables not in _found:
        _found[tables] = tuple(
            mapper.class_ for registry in _registries() for mapper in list(registry.mappers)
            if getattr(mapper.local_table, "name", None) in tables and "workspace" in mapper.columns
        )  # fmt: skip
    return _found[tables]


def scoped_classes() -> tuple[type, ...]:
    """Every mapped class, in either app, over a scoped table. Each must map ``workspace`` (a test checks)."""
    return _classes_over(SCOPED_TABLES)


def carried_classes() -> tuple[type, ...]:
    """Every mapped class, in either app, over a carried table. Each must map ``workspace`` (a test checks)."""
    return _classes_over(CARRIED_TABLES)


class ScopedTable(TableClause):
    """A lightweight Core ``table(...)`` of a scoped table: wherever it's read, it reads only the current workspace's rows."""

    inherit_cache = True


def table(name: str, *columns: ColumnClause[Any]) -> ScopedTable:
    """``sqlalchemy.table`` for a scoped table. A Core read of one must use this (a test checks)."""
    assert name in SCOPED_TABLES, f"{name} has no workspace column"
    return ScopedTable(name, *columns)


class BothTable(TableClause):
    """A Core ``table(...)`` of a scoped table read across both workspaces, on purpose (a test lists each with why)."""

    inherit_cache = True


def both_table(name: str, *columns: ColumnClause[Any]) -> BothTable:
    """``sqlalchemy.table`` for a scoped table, reading every workspace's rows: global outreach suppression (46.4)."""
    assert name in SCOPED_TABLES, f"{name} has no workspace column"
    return BothTable(name, *columns)


@compiles(ScopedTable)
def _only_this_workspaces_rows(element: ScopedTable, compiler: Any, **kw: Any) -> str:
    """Read as a same-named subquery of the workspace's rows. The value is bound when the query runs, so one cached
    statement serves both workspaces. An UPDATE or DELETE names the table itself; the listener adds its WHERE."""
    if kw.get("iscrud") or not kw.get("asfrom"):
        return str(compiler.visit_table(element, **kw))
    real = sa_table(element.name, *(column(c.name) for c in element.c), column("workspace"))
    rows = select(*(real.c[c.name] for c in element.c)).where(real.c.workspace == bindparam("only_workspace", callable_=_current.get, type_=String))
    inner = f"({compiler.process(rows, asfrom=False)})"
    # An alias of this table names the subquery itself ("... AS touched_deals"); an alias further out doesn't.
    aliased = getattr(kw.get("enclosing_alias"), "element", None) is element
    return inner if aliased else f"{inner} AS {compiler.preparer.format_table(element)}"


@event.listens_for(Session, "do_orm_execute")
def _only_this_workspace(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete) or state.is_column_load or state.is_relationship_load:
        return
    if state.execution_options.get("all_workspaces"):
        return
    # A statement the ORM derives from one already scoped (the SELECT before a bulk UPDATE) carries its criteria.
    if any(isinstance(option, LoaderCriteriaOption) and option.root_entity in scoped_classes() for option in state.statement._with_options):
        return
    workspace = current(state.session)
    statement = state.statement
    target = getattr(statement, "table", None)
    if (state.is_update or state.is_delete) and isinstance(target, ScopedTable):
        statement = statement.where(literal_column(f"{target.name}.workspace") == workspace)
    state.statement = statement.options(
        *(with_loader_criteria(cls, cls.workspace == workspace, include_aliases=True) for cls in scoped_classes())  # type: ignore[attr-defined]
    )


@event.listens_for(Session, "before_flush")
def _new_rows_join_this_workspace(session: Session, _context: Any, _instances: Any) -> None:
    classes = scoped_classes() + carried_classes()
    for row in session.new:
        if isinstance(row, classes) and getattr(row, "workspace", None) is None:
            row.workspace = current(session)  # type: ignore[attr-defined]


def _claims(request: Request) -> dict[str, Any]:
    from gtm.platform.config import get_settings

    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return {}
    settings = get_settings()
    try:
        return dict(jwt.decode(token.strip(), settings.jwt_secret, algorithms=[settings.jwt_algorithm]))
    except (jwt.PyJWTError, ValueError, TypeError):
        return {}


def _subject(request: Request) -> uuid.UUID | None:
    from gtm.platform.config import get_settings

    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    settings = get_settings()
    try:
        claims = jwt.decode(token.strip(), settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return uuid.UUID(str(claims.get("sub")))
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


async def may_work_in(app: Any, user_id: uuid.UUID, wanted: str) -> bool:
    from gtm.platform.db import background_sessions
    from gtm.platform.identity import UserRecord, capabilities_for

    # The same sessions as work done after a response, so a test's override reaches this too.
    sessions = app.dependency_overrides.get(background_sessions, background_sessions)()
    async with sessions() as session:
        user = await session.get(UserRecord, user_id)
        return bool(user and user.is_active and CAPABILITIES[wanted] in await capabilities_for(session, user.role, user.id))


def install(app: FastAPI) -> None:
    """Read the workspace off every request to either app (``/api/v1`` and ``/api/v2``)."""
    from gtm.platform.errors import problem_response

    @app.middleware("http")
    async def workspace_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        wanted = (request.headers.get(HEADER) or SALES).strip().lower()
        if wanted not in WORKSPACES:
            return problem_response(400, "No such workspace", f"{HEADER} is one of {', '.join(WORKSPACES)}.")
        if wanted in CAPABILITIES:
            user_id = _subject(request)
            if user_id is None or not await may_work_in(request.app, user_id, wanted):
                return problem_response(403, "Not allowed", f"{LABELS[wanted]} is only open to its team.")
        # The marketing team only looks at Sales' data, in whichever workspace the page is in: the role decides, not the header.
        marketer = wanted == MARKETING or _claims(request).get("role") in MARKETING_ROLES
        if marketer:
            path = request.url.path.removeprefix(request.scope.get("root_path", ""))
            under = lambda prefixes: any(path.startswith(f"/api/v{n}{prefix}") for n in (1, 2) for prefix in prefixes)  # noqa: E731
            if request.method not in _READS and under(SALES_DATA_PREFIXES if wanted == MARKETING else MARKETING_ROLE_NO_WRITE):
                return problem_response(403, "Not allowed", "Marketing can look at Sales and Partnerships but not change them.")
            if _claims(request).get("role") in MARKETING_ROLES and under(MARKETING_NO_READ):
                return problem_response(403, "Not allowed", "That page is for the sales team.")
        token = _current.set(wanted)
        try:
            return await call_next(request)
        finally:
            _current.reset(token)
