"""Fixtures for gtm tests: a real, migrated Postgres, and one rolled-back transaction per test.

Point ``GTM_TEST_DATABASE_URL`` at a server the tests may create databases on,
for example ``postgresql+asyncpg://beacon:beacon_dev@localhost:5432/postgres``.
Each test session creates a throwaway database, migrates it to head with the
real Alembic chain and drops it at the end. Without the variable, DB-backed
tests are skipped and the rest of the suite still runs.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import psycopg2
import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

REPO_ROOT = Path(__file__).resolve().parents[2]

# gtm settings come from the environment; give tests a signing secret when the
# runner doesn't provide one. Tokens are minted with whatever value is in effect.
os.environ.setdefault("JWT_SECRET", "gtm-test-signing-secret-of-at-least-32-bytes")


def _admin_dsn(server_url: str, database: str | None = None) -> str:
    url = make_url(server_url).set(drivername="postgresql")
    if database:
        url = url.set(database=database)
    return url.render_as_string(hide_password=False)


def _drop_database(server_url: str, name: str) -> None:
    conn = psycopg2.connect(_admin_dsn(server_url))
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        conn.close()


def _migrate(server_url: str, name: str) -> str | None:
    """Create ``name`` and run the real Alembic chain on it. Returns the error, if it failed."""
    conn = psycopg2.connect(_admin_dsn(server_url))
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{name}"')
    finally:
        conn.close()
    base = make_url(server_url).set(database=name)
    migrate = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        env={
            **os.environ,
            "SYNC_DATABASE_URL": base.set(drivername="postgresql").render_as_string(hide_password=False),
            "DATABASE_URL": base.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False),
        },
        capture_output=True,
        text=True,
    )
    if migrate.returncode != 0:
        _drop_database(server_url, name)
        return migrate.stderr[-4000:]
    return None


def _clone_from_template(server_url: str, template: str, name: str) -> None:
    """Migrate the template once per test run, then copy it.

    Under pytest-xdist every worker is its own process with its own session fixtures, so each used to replay the whole
    chain. Workers of one run share ``template`` (named after the run's uid) and take turns under an advisory lock: the
    first migrates it, the rest copy it. A worker that finds it gone (another finished and dropped it) migrates it again.
    """
    conn = psycopg2.connect(_admin_dsn(server_url))
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(hashtext(%s))", (template,))
            try:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (template,))
                if cur.fetchone() is None:
                    error = _migrate(server_url, template)
                    if error:
                        pytest.fail(f"alembic upgrade head failed:\n{error}")
                cur.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
            finally:
                cur.execute("SELECT pg_advisory_unlock(hashtext(%s))", (template,))
    finally:
        conn.close()


def _drop_template(server_url: str, template: str) -> None:
    """Whichever worker finishes first drops it; one still to copy migrates it again, so nothing waits on the others."""
    conn = psycopg2.connect(_admin_dsn(server_url))
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(hashtext(%s))", (template,))
            try:
                cur.execute(f'DROP DATABASE IF EXISTS "{template}" WITH (FORCE)')
            finally:
                cur.execute("SELECT pg_advisory_unlock(hashtext(%s))", (template,))
    finally:
        conn.close()


@pytest.fixture(scope="session")
def gtm_database_url() -> Iterator[str]:
    server_url = os.environ.get("GTM_TEST_DATABASE_URL")
    if not server_url:
        pytest.skip("Set GTM_TEST_DATABASE_URL to run the DB-backed gtm tests")

    name = f"gtm_test_{uuid.uuid4().hex[:10]}"
    run = os.environ.get("PYTEST_XDIST_TESTRUNUID")
    template = f"gtm_tpl_{run[:16]}" if run else None
    if template:
        _clone_from_template(server_url, template, name)
    else:
        error = _migrate(server_url, name)
        if error:
            pytest.fail(f"alembic upgrade head failed:\n{error}")

    async_url = make_url(server_url).set(database=name, drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    os.environ.setdefault("DATABASE_URL", async_url)
    try:
        yield async_url
    finally:
        _drop_database(server_url, name)
        if template:
            _drop_template(server_url, template)


@pytest_asyncio.fixture
async def db_session(gtm_database_url: str) -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is rolled back after the test.

    Code under test may commit: with ``create_savepoint`` a commit only
    releases a savepoint inside the outer transaction.
    """
    engine = create_async_engine(gtm_database_url, poolclass=NullPool)
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
        # Every workflow slot Studio IDs were seeded for has its webhook, as it will once someone pastes them in.
        await session.execute(text("UPDATE studio_job_slots SET webhook_sealed = 'https://external.beacon.li/api/v1/webhook/' || studio_id || '/runWorkflow?apiKey=test' WHERE kind = 'workflow' AND studio_id IS NOT NULL"))
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()


@pytest_asyncio.fixture
async def verify_off(db_session: AsyncSession) -> None:
    """Mark sent on LinkedIn as it was before Watchtower checked it: migration 267 switched the check on."""
    await db_session.execute(text("UPDATE linkedin_send_settings SET settings = settings - 'verify_mark_sent' WHERE id = 1"))


_SHARED_APP = None


def _the_app(request):
    """One FastAPI app per test process instead of one per test: building it (about a second and a half of CPU) was a large part of the suite.

    A test that adds routes, state or middleware to the app takes a fresh one with ``@pytest.mark.fresh_app``; everything else shares the
    process's app, and its per-test dependency overrides are cleared before and after every test."""
    global _SHARED_APP
    from gtm.app import create_app

    if request.node.get_closest_marker("fresh_app"):
        return create_app()
    if _SHARED_APP is None:
        _SHARED_APP = create_app()
    return _SHARED_APP


@pytest.fixture
def gtm_app(db_session: AsyncSession, request):
    from contextlib import asynccontextmanager

    from gtm.platform.db import background_sessions, get_session

    app = _the_app(request)
    app.dependency_overrides.clear()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    @asynccontextmanager
    async def _same_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = _session
    # Work scheduled after the response shares the test's transaction.
    app.dependency_overrides[background_sessions] = lambda: _same_session
    yield app
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def api(gtm_app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=gtm_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture(autouse=True)
def the_reach_pass_is_not_shared_between_requests(monkeypatch):
    """Tests write and read straight away: the short-lived shared pass (``analytics.reach.CACHE_SECONDS``) is off unless a test turns it on."""
    from gtm.modules.analytics import reach

    monkeypatch.setattr(reach, "CACHE_SECONDS", 0.0)
    reach._cache.clear()
    reach._inflight.clear()


@pytest.fixture(autouse=True)
def results_arrive_by_the_next_tick(monkeypatch):
    """Studio posts results on its own schedule. In tests, what a FakeStudio was told to post has landed by the next tick."""
    from gtm.modules.sourcing import runs
    from gtm.platform.types import utc_now_naive
    from tests.gtm.sourcing_helpers import FakeStudio

    real = runs.tick

    async def tick(session, studio=None, now=None):
        if isinstance(studio, FakeStudio):
            await studio.post_pending(session, now or utc_now_naive())
        return await real(session, studio, now)

    monkeypatch.setattr(runs, "tick", tick)


@pytest_asyncio.fixture
async def unseeded_chains(db_session: AsyncSession) -> None:
    """Start from no approval chains, as these tests were written: the seed migration (which fills Marketing's chains) runs with the test database, so a test about empty or its own chains clears them first."""
    from sqlalchemy.orm.attributes import flag_modified  # noqa: PLC0415

    from gtm.modules.content import chains  # noqa: PLC0415
    from gtm.modules.sourcing.settings import load  # noqa: PLC0415

    settings = await load(db_session)
    stored = dict(settings.event_sweeps or {})
    stored.pop(chains.CHAINS_KEY, None)
    settings.event_sweeps = stored
    flag_modified(settings, "event_sweeps")
    await db_session.commit()


@pytest.fixture
def old_flow_pieces_listed(monkeypatch):
    """Tests written before the P1 cutover rule (My day lists new-flow pieces only) use pieces with no channel: this lets them keep checking what they were written for (titles, tiles, reasons)."""
    from gtm.modules.content import pieces_view

    async def everything(session, pieces):  # noqa: ANN001
        return list(pieces)

    monkeypatch.setattr(pieces_view, "new_flow_only", everything)
