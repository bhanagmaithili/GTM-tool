"""Deal write paths: bulk update, PUT/PATCH merge semantics, stage moves.

Pure-logic tests: the session is a stub and the DB-touching helpers are
monkeypatched, so these run without Postgres.
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.api.v1.endpoints import deals
from app.models.deal import Deal


def _deal(**overrides) -> Deal:
    base = dict(
        id=uuid4(),
        name="Acme",
        pipeline_type="deal",
        stage="demo_scheduled",
        company_id=uuid4(),
        qualification=None,
        tags=[],
        use_case=[],
        created_at=datetime(2026, 10, 1),
        updated_at=datetime(2026, 10, 1),
    )
    base.update(overrides)
    return Deal(**base)


def _user(**overrides):
    base = dict(id=uuid4(), name="Rep", email="rep@beacon.li", role="ae", is_admin=False)
    base.update(overrides)
    return SimpleNamespace(**base)


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return iter(self._rows)


def _session(rows=()):
    session = MagicMock()
    session.execute = AsyncMock(return_value=_Scalars(list(rows)))
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    return session


@pytest.fixture
def published(monkeypatch):
    events: list[tuple] = []
    monkeypatch.setattr(
        deals.broadcaster,
        "publish_deal_change",
        lambda kind, deal_id, stage=None: events.append((kind, deal_id, stage)),
    )
    return events


@pytest.fixture
def no_side_effects(monkeypatch):
    """Stub the audit helpers so a test only sees the endpoint's own logic."""
    monkeypatch.setattr(deals, "record_deal_stage_milestone", AsyncMock())
    monkeypatch.setattr(deals, "record_stage_transition", AsyncMock())
    # What the stage note asks has its own tests (tests/gtm/test_gtm_stage_notes.py).
    monkeypatch.setattr(deals.stage_notes, "stages_needing_note", AsyncMock(return_value=frozenset()))
    # Who owns a deal that moves to a live stage has its own tests (tests/gtm/test_gtm_deal_owners.py).
    monkeypatch.setattr(deals.deal_owners, "fill", AsyncMock(return_value={}))
    # What a stage asks of MEDDPICC has its own tests (tests/gtm/test_gtm_meddpicc_moves.py).
    monkeypatch.setattr(deals, "_check_meddpicc", AsyncMock())
    monkeypatch.setattr(deals, "_check_meddpicc_bulk", AsyncMock())

    async def fake_update(self, obj, data, *, commit=True):
        for key, value in data.items():
            setattr(obj, key, value)
        return obj

    monkeypatch.setattr(deals.DealRepository, "update", fake_update)


# ── B1: bulk update ──────────────────────────────────────────────────────────


async def test_bulk_update_returns_count_and_broadcasts_each_deal(published, no_side_effects):
    first, second = _deal(), _deal()
    session = _session([first, second])
    payload = deals.BulkDealUpdate(deal_ids=[first.id, second.id], add_tags=["hot"])

    result = await deals.bulk_update_deals(payload, session, _user())

    assert result == {"updated": 2}
    assert first.tags == ["hot"] and second.tags == ["hot"]
    assert [event[1] for event in published] == [str(first.id), str(second.id)]
    assert all(event[0] == "deal.updated" for event in published)
    session.commit.assert_awaited()
    from sqlalchemy.dialects import postgresql

    select_sql = str(session.execute.call_args_list[0].args[0].compile(dialect=postgresql.dialect()))
    assert "FOR NO KEY UPDATE" in select_sql and "ORDER BY deals.id" in select_sql


async def test_bulk_update_skips_unchanged_deals_in_count_and_broadcast(published, no_side_effects):
    tagged = _deal(tags=["hot"])
    untagged = _deal()
    session = _session([tagged, untagged])
    payload = deals.BulkDealUpdate(deal_ids=[tagged.id, untagged.id], add_tags=["hot"])

    result = await deals.bulk_update_deals(payload, session, _user())

    # The already-tagged deal gets no write, so it is neither counted nor
    # broadcast (every broadcast makes every open Pipeline tab refetch).
    assert result == {"updated": 1}
    assert [event[1] for event in published] == [str(untagged.id)]


# ── D6: PUT/PATCH merge qualification per key ────────────────────────────────


@pytest.fixture
def put_env(monkeypatch, no_side_effects, published):
    """A stub session around one stored deal, for update_deal/patch_deal."""

    def build(deal: Deal):
        session = _session()
        session.get = AsyncMock(return_value=deal)
        monkeypatch.setattr(deals, "can_view_all_deals", AsyncMock(return_value=True))
        monkeypatch.setattr(deals.DealRepository, "get_with_joins", AsyncMock(return_value=deal))
        return session

    return build


async def test_put_merges_qualification_into_stored_copy(put_env):
    deal = _deal(qualification={
        "close_reason": "budget",
        "close_reason_detail": "Cut in Q3",
        "meddpicc": {"metrics": 1, "champion": 2},
    })
    session = put_env(deal)

    payload = deals.DealUpdate(qualification={"meddpicc": {"metrics": 3}})
    await deals.update_deal(deal.id, payload, session, _user())

    assert deal.qualification == {
        "close_reason": "budget",
        "close_reason_detail": "Cut in Q3",
        "meddpicc": {"metrics": 3, "champion": 2},
    }


async def test_put_null_key_clears_only_that_key(put_env):
    deal = _deal(qualification={"meddpicc": {"metrics": 1}, "meddpicc_ai": {"generated_at": "x"}})
    session = put_env(deal)

    await deals.update_deal(deal.id, deals.DealUpdate(qualification={"meddpicc_ai": None}), session, _user())

    assert deal.qualification == {"meddpicc": {"metrics": 1}}


async def test_put_locks_the_row_before_merging(put_env):
    deal = _deal(qualification={"meddpicc": {"metrics": 1}})
    session = put_env(deal)

    await deals.update_deal(deal.id, deals.DealUpdate(qualification={"meddpicc": {"metrics": 2}}), session, _user())

    _, kwargs = session.get.call_args
    assert kwargs["with_for_update"] == {"key_share": True}
    assert kwargs["populate_existing"] is True


# ── P4: a PUT/PATCH that changes nothing writes nothing ──────────────────────


async def test_noop_patch_does_not_write_or_broadcast(put_env, published, monkeypatch):
    stamped = datetime(2026, 10, 1)
    deal = _deal(
        name="Acme",
        value=100,
        next_step="Send proposal",
        qualification={"meddpicc": {"metrics": 2}},
        updated_at=stamped,
    )
    session = put_env(deal)
    update = AsyncMock()
    monkeypatch.setattr(deals.DealRepository, "update", update)

    payload = deals.DealUpdate(
        name="Acme",
        value=100,
        next_step="  Send proposal ",
        stage="demo_scheduled",
        qualification={"meddpicc": {"metrics": 2}},
    )
    await deals.patch_deal(deal.id, payload, session, _user())

    update.assert_not_awaited()
    session.commit.assert_not_awaited()
    assert deal.updated_at == stamped
    assert published == []


async def test_restating_next_step_does_not_invent_a_due_date(put_env, published):
    deal = _deal(next_step="Call back", next_step_due_at=None)
    session = put_env(deal)

    await deals.update_deal(deal.id, deals.DealUpdate(next_step="Call back"), session, _user())

    assert deal.next_step_due_at is None
    assert published == []


async def test_real_change_still_writes_and_broadcasts(put_env, published):
    deal = _deal(priority="normal")
    session = put_env(deal)

    await deals.update_deal(deal.id, deals.DealUpdate(priority="high", name=deal.name), session, _user())

    assert deal.priority == "high"
    assert [event[0] for event in published] == ["deal.updated"]
    session.commit.assert_awaited()


# ── One stage-transition path for PUT, PATCH, move and bulk ──────────────────


class _Tasks:
    def __init__(self):
        self.calls = []

    def add_task(self, fn, *args, **kwargs):
        self.calls.append((fn, args, kwargs))


@pytest.fixture
def transition_env(monkeypatch, put_env):
    monkeypatch.setattr(deals, "_valid_stages", AsyncMock(return_value=frozenset({
        "demo_scheduled", "demo_done", "closed_won", "closed_lost",
    })))
    backfill = AsyncMock()
    import app.services.disposition_effects as disposition_effects

    monkeypatch.setattr(disposition_effects, "backfill_orphaned_meeting_booked_calls", backfill)
    return SimpleNamespace(build=put_env, backfill=backfill)


async def test_closing_a_committed_deal_clears_the_tick_and_nothing_else_does(transition_env, monkeypatch, published):
    monkeypatch.setattr(deals, "load_pipeline", AsyncMock(return_value=SimpleNamespace(closed_ids={"closed_won", "closed_lost"})))
    moving = _deal(stage="demo_scheduled", commit_to_deal=True)
    await deals.update_deal(moving.id, deals.DealUpdate(stage="demo_done"), transition_env.build(moving), _user())
    assert moving.stage == "demo_done" and moving.commit_to_deal is True

    closing = _deal(stage="demo_done", commit_to_deal=True)
    await deals.update_deal(closing.id, deals.DealUpdate(stage="closed_lost", reason="budget"), transition_env.build(closing), _user())
    assert closing.stage == "closed_lost" and closing.commit_to_deal is False


async def test_a_rep_picks_only_referral_and_partner_and_clearing_goes_back_to_what_the_crm_works_out(put_env, published):
    deal = _deal(source="outbound", is_marketing_lead=True, marketing_source="events:SaaStr")
    session = put_env(deal)
    with pytest.raises(deals.ValidationError):
        await deals.update_deal(deal.id, deals.DealUpdate(source="inbound"), session, _user())
    assert deal.source == "outbound"
    await deals.update_deal(deal.id, deals.DealUpdate(source="referral"), put_env(deal), _user())
    assert deal.source == "referral"
    await deals.update_deal(deal.id, deals.DealUpdate(source=None), put_env(deal), _user())
    assert deal.source == "event"


async def test_put_to_closed_lost_requires_a_reason_like_a_move(transition_env):
    deal = _deal(stage="demo_done")
    session = transition_env.build(deal)

    with pytest.raises(deals.ValidationError):
        await deals.update_deal(deal.id, deals.DealUpdate(stage="closed_lost"), session, _user())
    assert deal.stage == "demo_done"
    session.commit.assert_not_awaited()


async def test_put_stage_change_records_reason_alerts_and_commits_once(transition_env, published):
    deal = _deal(stage="demo_done", qualification={"meddpicc": {"metrics": 1}})
    session = transition_env.build(deal)
    tasks = _Tasks()

    payload = deals.DealUpdate(stage="closed_lost", reason="budget", reason_detail="Frozen")
    await deals.update_deal(deal.id, payload, session, _user(), tasks)

    assert deal.stage == "closed_lost"
    assert deal.qualification["close_reason"] == "budget"
    assert deal.qualification["close_reason_detail"] == "Frozen"
    assert deal.qualification["meddpicc"] == {"metrics": 1}
    deals.record_stage_transition.assert_awaited_once()
    assert deals.record_stage_transition.call_args.kwargs["reason"] == "budget"
    deals.record_deal_stage_milestone.assert_awaited_once()
    assert session.commit.await_count == 1
    assert [event[0] for event in published] == ["deal.stage_changed"]
    (fn, args, _), = tasks.calls
    assert fn is deals._send_stage_change_alert_background
    assert [(m.from_stage, m.to_stage) for m in args[0]] == [("demo_done", "closed_lost")]


async def test_put_reason_merges_with_a_qualification_edit_in_the_same_request(transition_env):
    deal = _deal(stage="demo_done", qualification={"meddpicc": {"metrics": 1}})
    session = transition_env.build(deal)

    payload = deals.DealUpdate(
        stage="closed_won",
        reason="other",
        qualification={"meddpicc": {"champion": 3}},
    )
    await deals.update_deal(deal.id, payload, session, _user())

    assert deal.qualification["meddpicc"] == {"metrics": 1, "champion": 3}
    assert deal.qualification["close_outcome"] == "won"


async def test_put_into_demo_scheduled_runs_the_demo_backfill(transition_env):
    deal = _deal(stage="demo_done")
    session = transition_env.build(deal)

    await deals.update_deal(deal.id, deals.DealUpdate(stage="demo_scheduled"), session, _user())

    transition_env.backfill.assert_awaited_once()
    assert transition_env.backfill.call_args.kwargs["deal_id"] == deal.id


async def test_move_stage_shares_the_transition(transition_env, published):
    deal = _deal(stage="demo_done")
    session = transition_env.build(deal)
    tasks = _Tasks()

    await deals.move_stage(
        deal.id, deals.DealStageMoveRequest(stage="demo_scheduled"), session, _user(), tasks
    )

    assert deal.stage == "demo_scheduled"
    transition_env.backfill.assert_awaited_once()
    assert session.commit.await_count == 1
    assert len(tasks.calls) == 1


async def test_bulk_stage_move_sends_one_alert_listing_every_deal(transition_env, published):
    first, second = _deal(stage="demo_done"), _deal(stage="demo_done")
    session = _session([first, second])
    tasks = _Tasks()

    payload = deals.BulkDealUpdate(deal_ids=[first.id, second.id], stage="demo_scheduled")
    result = await deals.bulk_update_deals(payload, session, _user(), tasks)

    assert result == {"updated": 2}
    assert transition_env.backfill.await_count == 2
    assert session.commit.await_count == 1
    assert [event[0] for event in published] == ["deal.stage_changed", "deal.stage_changed"]
    (fn, args, _), = tasks.calls
    assert [m.deal_name for m in args[0]] == [first.name, second.name]


async def test_bulk_closed_lost_without_reason_changes_nothing(transition_env):
    deal = _deal(stage="demo_done")
    session = _session([deal])

    with pytest.raises(deals.ValidationError):
        await deals.bulk_update_deals(
            deals.BulkDealUpdate(deal_ids=[deal.id], stage="closed_lost"), session, _user()
        )
    assert deal.stage == "demo_done"
    session.add.assert_not_called()


# ── R6: stage alerts follow the non-production allowlist ─────────────────────


def test_stage_alert_recipients_filtered_outside_production(monkeypatch):
    from app.config import settings as app_settings

    monkeypatch.setattr(app_settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(app_settings, "SALES_REPORT_NONPROD_RECIPIENTS", "dev@beacon.li, QA@beacon.li")

    recipients = deals._stage_alert_recipients(["ceo@beacon.li", "dev@beacon.li", "qa@beacon.li", ""])

    assert recipients == ["dev@beacon.li", "qa@beacon.li"]


def test_stage_alert_recipients_unfiltered_in_production(monkeypatch):
    from app.config import settings as app_settings

    monkeypatch.setattr(app_settings, "ENVIRONMENT", "production")
    assert deals._stage_alert_recipients(["ceo@beacon.li", " "]) == ["ceo@beacon.li"]
    assert deals._stage_alert_recipients(None) == []


# ── create_deal: deal, activity and first history row commit together ────────


@pytest.fixture
def create_env(monkeypatch, published):
    import app.services.account_status as account_status
    import app.services.deal_linker as deal_linker
    import app.services.disposition_effects as disposition_effects

    order: list[str] = []
    session = _session()
    session.execute = AsyncMock(return_value=MagicMock(first=lambda: None))
    session.commit = AsyncMock(side_effect=lambda: order.append("commit"))
    session.add = MagicMock(side_effect=lambda obj: order.append(f"add:{type(obj).__name__}"))
    # create_deal looks up the account to flag Marketing Inbound deals.
    session.get = AsyncMock(return_value=None)

    async def fake_create(self, data, *, commit=True):
        order.append(f"create(commit={commit})")
        return _deal(**{k: v for k, v in data.items() if k in Deal.model_fields})

    monkeypatch.setattr(deals.DealRepository, "create", fake_create)
    monkeypatch.setattr(deals.DealRepository, "get_with_joins", AsyncMock(return_value=None))
    monkeypatch.setattr(deals.open_deals, "open_deals_for_account", AsyncMock(return_value=[]))  # the one-deal-per-account lookup is tested in tests/gtm/test_gtm_one_deal_per_account.py
    monkeypatch.setattr(deals, "_valid_stages", AsyncMock(return_value=frozenset({"demo_scheduled"})))
    monkeypatch.setattr(deals, "record_deal_stage_milestone", AsyncMock(side_effect=lambda *a, **k: order.append("milestone")))
    monkeypatch.setattr(deals, "record_stage_transition", AsyncMock(side_effect=lambda *a, **k: order.append("history")))
    helpers = SimpleNamespace(
        link=AsyncMock(side_effect=RuntimeError("linker down")),
        contacts=AsyncMock(),
        calls=AsyncMock(),
        bump=AsyncMock(),
    )
    monkeypatch.setattr(deal_linker, "reconcile_deal_stakeholders", helpers.link)
    monkeypatch.setattr(disposition_effects, "backfill_meeting_booked_contacts_for_new_deal", helpers.contacts)
    monkeypatch.setattr(disposition_effects, "backfill_orphaned_meeting_booked_calls", helpers.calls)
    monkeypatch.setattr(account_status, "bump_company_account_status", helpers.bump)
    return SimpleNamespace(session=session, order=order, helpers=helpers)


async def test_a_new_deal_takes_an_empty_ae_and_sdr_from_its_account_and_works_out_its_source(create_env, monkeypatch, published):
    ae, sdr, mine = uuid4(), uuid4(), uuid4()
    created = {}
    original = deals.DealRepository.create

    async def keep(self, data, *, commit=True):
        created.update(data)
        return await original(self, data, commit=commit)

    monkeypatch.setattr(deals.DealRepository, "create", keep)
    create_env.session.get = AsyncMock(return_value=SimpleNamespace(assigned_to_id=ae, sdr_id=sdr, lead_origin=None, role="ae"))
    # Everyone here is still on the team. Someone who's left is in tests/gtm/test_gtm_deal_owners.py.
    monkeypatch.setattr(deals.deal_owners, "present", AsyncMock(side_effect=lambda session, ids: {who for who in ids if who}))

    payload = deals.DealCreate(name="Acme", company_id=uuid4(), stage="demo_scheduled", meeting_booked_from="Call", source="inbound")
    await deals.create_deal(payload, create_env.session, _user())
    assert (created["assigned_to_id"], created["sdr_id"], created["source"]) == (ae, sdr, "cold_call")

    payload = deals.DealCreate(name="Acme 2", company_id=uuid4(), stage="demo_scheduled", assigned_to_id=mine, source="partner")
    await deals.create_deal(payload, create_env.session, _user())
    assert (created["assigned_to_id"], created["sdr_id"], created["source"]) == (mine, sdr, "partner")


async def test_create_deal_commits_once_after_its_audit_rows(create_env, published):
    payload = deals.DealCreate(name="Acme", company_id=uuid4(), stage="demo_scheduled")

    await deals.create_deal(payload, create_env.session, _user())

    order = create_env.order
    assert order[0] == "create(commit=False)"
    assert order.count("commit") == 1 and order[-1] == "commit"
    assert order.index("add:Activity") < order.index("commit")
    assert order.index("history") < order.index("commit")
    assert [event[0] for event in published] == ["deal.created"]


async def test_create_deal_survives_a_failing_best_effort_helper(create_env):
    payload = deals.DealCreate(name="Acme", company_id=uuid4(), stage="demo_scheduled")

    await deals.create_deal(payload, create_env.session, _user())

    # The stakeholder linker blew up inside its savepoint; the later helpers
    # still ran and the deal still committed.
    create_env.helpers.contacts.assert_awaited_once()
    create_env.helpers.calls.assert_awaited_once()
    create_env.helpers.bump.assert_awaited_once()
    assert create_env.session.begin_nested.call_count == 4
    assert create_env.order[-1] == "commit"


# ── D2: Drive links must be https Google Drive/Docs URLs ─────────────────────


@pytest.mark.parametrize("link", [
    "https://drive.google.com/file/d/abc/view?usp=drivesdk",
    "https://docs.google.com/document/d/abc/edit",
    "  https://docs.google.com/spreadsheets/d/abc  ",
])
def test_drive_link_accepts_google_drive_and_docs(link):
    payload = deals.LinkDriveDocumentRequest(drive_file_id="abc", filename="x", web_view_link=link)
    assert payload.web_view_link == link.strip()


@pytest.mark.parametrize("link", [
    "javascript:alert(document.cookie)",
    "java\tscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "http://drive.google.com/file/d/abc",
    "https://evil.example/drive.google.com",
    "https://drive.google.com@evil.example/x",
    "drive.google.com/file/d/abc",
])
def test_drive_link_rejects_anything_else(link):
    from pydantic import ValidationError as PydanticValidationError

    with pytest.raises(PydanticValidationError):
        deals.LinkDriveDocumentRequest(drive_file_id="abc", filename="x", web_view_link=link)


def test_drive_link_may_be_omitted():
    assert deals.LinkDriveDocumentRequest(drive_file_id="abc", filename="x").web_view_link is None
    assert deals.LinkDriveDocumentRequest(drive_file_id="abc", filename="x", web_view_link="").web_view_link is None


async def test_download_refuses_to_redirect_to_a_stored_unsafe_link(monkeypatch):
    from app.models.deal_document import DealDocument

    deal = _deal()
    doc = DealDocument(
        id=uuid4(), deal_id=deal.id, filename="x", source="drive",
        drive_file_id="abc", drive_web_view_link="javascript:alert(1)",
    )
    session = _session()
    session.get = AsyncMock(return_value=doc)
    monkeypatch.setattr(deals, "_get_visible_deal_or_404", AsyncMock(return_value=deal))

    with pytest.raises(deals.NotFoundError):
        await deals.download_deal_document(deal.id, doc.id, session, _user())

    doc.drive_web_view_link = "https://drive.google.com/file/d/abc/view"
    response = await deals.download_deal_document(deal.id, doc.id, session, _user())
    assert response.headers["location"] == "https://drive.google.com/file/d/abc/view"
