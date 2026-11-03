"""Which workspace a request works in, Sales or Partnerships (spec 46.2), and the rows each one sees.

Pages under ``/partners/`` send ``X-Workspace: partner``. The middleware lets that through only for people with
``partner_workspace`` (46.1) and answers 403 to anyone else, before any route runs. Every ORM query in either app then
sees only that workspace's rows of the tables in ``SCOPED_TABLES``, so one sales service serves both workspaces and a
sales page can never show a partner row. No header means Sales, so nothing changes for anyone who never sends one.

A background job works in Sales unless it calls ``scope(session, "partner")``. A read that must see both workspaces (a
domain lookup, the "Also a sales account" line) passes ``ALL_WORKSPACES`` as execution options. Core ``table(...)``
queries and raw SQL aren't covered, so each one that reads a scoped table filters by hand.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, Literal, get_args

import jwt
from fastapi import FastAPI, Request
from fastapi.responses import Response
from sqlalchemy import event, literal_column, select
from sqlalchemy.orm import Mapper, ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.orm.util import LoaderCriteriaOption
from sqlalchemy.sql import visitors
from sqlalchemy.sql.expression import Alias, ColumnClause, TableClause

Workspace = Literal["sales", "partner"]
WORKSPACES: tuple[str, ...] = get_args(Workspace)
SALES: Workspace = "sales"
PARTNER: Workspace = "partner"
HEADER = "X-Workspace"
CAPABILITY = "partner_workspace"
ALL_WORKSPACES: dict[str, Any] = {"all_workspaces": True}
# Tables whose every row belongs to one workspace, by their `workspace` column.
SCOPED_TABLES: frozenset[str] = frozenset({"deals"})

_INFO_KEY = "workspace"
_current: ContextVar[str] = ContextVar("workspace", default=SALES)


def current(session: Any = None) -> Workspace:
    """The session's own workspace if a job set one, else the request's."""
    info = getattr(session, "info", None) if session is not None else None
    chosen = info.get(_INFO_KEY) if isinstance(info, dict) else None
    return chosen if chosen in WORKSPACES else _current.get()  # type: ignore[return-value]


def scope(session: Any, workspace: Workspace) -> None:
    """Make every later query on this session (sync or async) see only ``workspace``."""
    session.info[_INFO_KEY] = workspace


def workspaces_of(actor: Any) -> list[str]:
    return [SALES, PARTNER] if CAPABILITY in actor.capabilities else [SALES]


# Who leads sales opens in Sales even with Partnerships; everyone else with Partnerships is on the partnerships team (46.3).
SALES_LEADS = frozenset({"ceo", "sales_head"})


def home_workspace(actor: Any, last: Any) -> Workspace:
    """Where someone opens: the workspace they last chose, if they still may work there, else by their job."""
    mine = workspaces_of(actor)
    if last in mine:
        return last  # type: ignore[no-any-return]
    return PARTNER if PARTNER in mine and actor.role not in SALES_LEADS else SALES


def _registries() -> list[Any]:
    from sqlmodel.main import default_registry

    from gtm.platform.db import Base

    return [Base.registry, default_registry]


_found: dict[int, tuple[type, ...]] = {}


def scoped_classes() -> tuple[type, ...]:
    """Every mapped class, in either app, over a scoped table. Each must map ``workspace`` (a test checks).

    Worked out again whenever a model is imported late (a worker loads modules as it needs them), so none is missed.
    """
    mappers = [mapper for registry in _registries() for mapper in list(registry.mappers)]
    if (cached := _found.get(len(mappers))) is not None:
        return cached
    found = tuple(
        mapper.class_ for mapper in mappers
        if isinstance(mapper, Mapper) and getattr(mapper.local_table, "name", None) in SCOPED_TABLES and "workspace" in mapper.columns
    )  # fmt: skip
    _found.clear()
    _found[len(mappers)] = found
    return found


def _scoped_table(from_: Any) -> TableClause | None:
    """The lightweight ``table("deals", ...)`` behind a FROM (itself or an alias of it), if it's a scoped one."""
    base = from_.element if isinstance(from_, Alias) else from_
    return base if type(base) is TableClause and base.name in SCOPED_TABLES else None


def scope_core(statement: Any, workspace: str) -> Any:
    """Core reads of a scoped table read a same-named subquery of only this workspace's rows instead.

    A Core ``table(...)`` declares only the columns its module reads, never ``workspace``, so the filter is written
    against the real table inside the subquery. An UPDATE or DELETE on one gets the filter added to its WHERE.
    """
    froms = (element for element in visitors.iterate(statement) if isinstance(element, (TableClause, Alias)))
    if not any(_scoped_table(element) is not None for element in froms):
        return statement
    target = getattr(statement, "table", None)
    if (statement.is_update or statement.is_delete) and (base := _scoped_table(target)) is not None:
        statement = statement.where(literal_column(f"{base.name}.workspace") == workspace)
    swapped: dict[Any, Any] = {}

    def swap(from_: Any) -> Any:
        if from_ not in swapped:
            base = _scoped_table(from_)
            assert base is not None
            only = select(*base.c).where(literal_column(f"{base.name}.workspace") == workspace)
            swapped[from_] = only.subquery(from_.name)
        return swapped[from_]

    def replace(element: Any) -> Any:
        if element is target:
            return None
        if isinstance(element, (TableClause, Alias)) and _scoped_table(element) is not None:
            return swap(element)
        table_of = getattr(element, "table", None) if isinstance(element, ColumnClause) else None
        if table_of is not None and table_of is not target and _scoped_table(table_of) is not None:
            return swap(table_of).c[element.key]
        return None

    return visitors.replacement_traverse(statement, {}, replace)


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
    statement = scope_core(state.statement, workspace)
    state.statement = statement.options(
        *(with_loader_criteria(cls, cls.workspace == workspace, include_aliases=True) for cls in scoped_classes())  # type: ignore[attr-defined]
    )


@event.listens_for(Session, "before_flush")
def _new_rows_join_this_workspace(session: Session, _context: Any, _instances: Any) -> None:
    classes = scoped_classes()
    for row in session.new:
        if isinstance(row, classes) and getattr(row, "workspace", None) is None:
            row.workspace = current(session)  # type: ignore[attr-defined]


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


async def may_work_in_partner(app: Any, user_id: uuid.UUID) -> bool:
    from gtm.platform.db import background_sessions
    from gtm.platform.identity import UserRecord, capabilities_for

    # The same sessions as work done after a response, so a test's override reaches this too.
    sessions = app.dependency_overrides.get(background_sessions, background_sessions)()
    async with sessions() as session:
        user = await session.get(UserRecord, user_id)
        return bool(user and user.is_active and CAPABILITY in await capabilities_for(session, user.role, user.id))


def install(app: FastAPI) -> None:
    """Read the workspace off every request to either app (``/api/v1`` and ``/api/v2``)."""
    from gtm.platform.errors import problem_response

    @app.middleware("http")
    async def workspace_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        wanted = (request.headers.get(HEADER) or SALES).strip().lower()
        if wanted not in WORKSPACES:
            return problem_response(400, "No such workspace", f"{HEADER} is sales or partner.")
        if wanted == PARTNER:
            user_id = _subject(request)
            if user_id is None or not await may_work_in_partner(request.app, user_id):
                return problem_response(403, "Not allowed", "Partnerships is only open to the partnerships team.")
        token = _current.set(wanted)
        try:
            return await call_next(request)
        finally:
            _current.reset(token)
