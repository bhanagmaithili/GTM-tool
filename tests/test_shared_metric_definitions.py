"""One definition of "email sent", "connected call" and "LinkedIn touch".

The Team Activity Report showed 0 Instantly and 0 Replied emails for every rep
(it attributed by created_by_id, which Instantly rows never carry); its
"Manual Email" counted mail reps RECEIVED and teammates' mail they were CC'd
on (personal inbox sync stores both with created_by_id = the syncing rep);
LinkedIn quick-logs (type="linkedin", no medium) were missing; and the
dashboard, scorecard and pod report each had their own "connected call".
"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.services import performance_metrics as pm
from app.services.metric_definitions import (
    EmailSendCounter,
    build_sender_index,
    connected_call_filter,
    email_event_kind,
    email_reply_rep_id,
    email_send_rep_id,
    is_connected_call,
    is_linkedin_touch,
    is_outbound_send,
    linkedin_touch_filter,
)

ANNIE, JACOB = uuid4(), uuid4()
USERS = [SimpleNamespace(id=ANNIE, email="annie@beacon.li"), SimpleNamespace(id=JACOB, email="jacob@beacon.li")]
# Annie's Instantly mailbox has a different local-part than her CRM login.
ALIASES = [SimpleNamespace(user_id=ANNIE, email="a.k@beaconli.com")]
INDEX = build_sender_index(USERS, ALIASES)
T0 = datetime(2026, 10, 20, 10, 0)


def _email(**overrides):
    values = dict(
        id=uuid4(), type="email", medium="email", source=None, external_source=None,
        created_by_id=None, deal_id=None, contact_id=None, created_at=T0,
        email_message_id=None, email_subject="Hi", email_from=None, email_to="p@acme.com",
        email_cc=None, email_bcc=None, event_metadata={"event_type": "email_sent"},
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _sql(expression) -> str:
    return str(expression.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})).lower()


# ── Email sends ──────────────────────────────────────────────────────────────


def test_instantly_send_belongs_to_the_sending_mailbox_not_created_by():
    row = _email(source="instantly", external_source="instantly_sync", email_from="a.k@beaconli.com")
    assert is_outbound_send(row, INDEX)
    assert email_send_rep_id(row, INDEX) == ANNIE


def test_mail_received_in_a_personal_inbox_is_not_a_send():
    inbound = _email(source="personal_email_sync", created_by_id=ANNIE, email_from="prospect@acme.com",
                     event_metadata={})
    assert not is_outbound_send(inbound, INDEX)


def test_a_teammates_mail_cc_copy_is_not_the_syncing_reps_send():
    copy_in_jacobs_inbox = _email(source="personal_email_sync", created_by_id=JACOB,
                                  email_from="annie@beacon.li", event_metadata={})
    annies_own_copy = _email(source="personal_email_sync", created_by_id=ANNIE,
                             email_from="annie@beacon.li", event_metadata={})
    assert not is_outbound_send(copy_in_jacobs_inbox, INDEX)
    assert is_outbound_send(annies_own_copy, INDEX)
    assert email_send_rep_id(annies_own_copy, INDEX) == ANNIE


def test_each_message_id_counts_once_per_rep():
    counter = EmailSendCounter()
    first = _email(source="personal_email_sync", created_by_id=ANNIE, email_from="annie@beacon.li",
                   email_message_id="<m1>", event_metadata={})
    second_deal_link = _email(source="gmail_sync", email_from="annie@beacon.li", email_message_id="<m1>")
    assert counter.count(first, "annie") == "manual"
    assert counter.count(second_deal_link, "annie") is None


def test_manual_log_counts_as_a_send_only_when_it_logs_a_send():
    sent = _email(source="manual", medium=None, created_by_id=JACOB,
                  event_metadata={"event_type": "manual_email_logged", "email_status": "sent"})
    replied = _email(source="manual", medium=None, created_by_id=JACOB,
                     event_metadata={"event_type": "manual_email_logged", "email_status": "replied"})
    assert is_outbound_send(sent, INDEX) and email_send_rep_id(sent, INDEX) == JACOB
    assert email_event_kind(replied) is None


def test_reply_belongs_to_the_rep_it_was_sent_to():
    reply = _email(source="instantly", email_from="a.k@beaconli.com", email_to="prospect@acme.com",
                   event_metadata={"event_type": "reply_received"})
    assert email_event_kind(reply) == "reply"
    assert email_reply_rep_id(reply, INDEX) == ANNIE
    to_jacob = _email(email_from="prospect@acme.com", email_to="jacob@beacon.li",
                      event_metadata={"event_type": "reply_received"})
    assert email_reply_rep_id(to_jacob, INDEX) == JACOB


# ── Calls / LinkedIn ─────────────────────────────────────────────────────────


def _call(**overrides):
    values = dict(source="manual", call_outcome=None, content="", call_duration=None)
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    "row, connected",
    [
        (_call(call_outcome="connected"), True),
        (_call(call_outcome="callback"), True),  # dashboard counted it, pod report did not
        (_call(call_outcome="answered", source="aircall"), True),
        # Legacy manual rows kept the UI default "attempted" whatever was picked.
        (_call(call_outcome="attempted", content="Interested/Follow-up Required call with A"), True),
        (_call(call_outcome="attempted", content="No Answer/Busy Signal call with A"), False),
        (_call(call_outcome="voicemail", source="aircall", call_duration=90), False),
        (_call(source="aircall", call_duration=75), True),  # no outcome, a minute of talk
        (_call(source="aircall", content="interested/follow-up required"), False),  # label only counts on manual logs
    ],
)
def test_one_connected_call_definition(row, connected):
    assert is_connected_call(row) is connected


def test_connected_call_sql_matches_the_python_rule():
    sql = _sql(connected_call_filter())
    assert "callback" in sql and "answered" in sql
    assert "call back later/rescheduled%" in sql
    assert "activities.source) = 'manual'" in sql
    assert "coalesce(activities.call_duration, 0) >= 60" in sql


def test_linkedin_quick_log_without_medium_is_a_touch():
    assert is_linkedin_touch(SimpleNamespace(type="linkedin", medium=None))
    sql = _sql(linkedin_touch_filter())
    assert "lower(activities.medium)" in sql and "lower(activities.type)" in sql


# ── The scorecard / team report engine ───────────────────────────────────────


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _QueuedSession:
    """Answers execute() calls in order: email rows, users, aliases, owners."""

    def __init__(self, *results):
        self._results = list(results)
        self.info: dict = {}

    async def execute(self, _stmt):
        return _Result(self._results.pop(0))


class _EveryRepOwnsIt:
    """Stands in for the current-owner reader: whoever did it counts (the rule itself is tested in tests/gtm/test_gtm_legacy_touch_owners.py)."""

    def credit(self, rep, _contact_id, _deal_id):
        from gtm.platform.ownership import Credit

        return Credit(rep, True, "")


@pytest.fixture
def owns_everything(monkeypatch):
    async def owners_of(_session):
        return _EveryRepOwnsIt()

    monkeypatch.setattr(pm, "owners_of", owners_of)


async def test_email_counts_attribute_instantly_and_replies_per_rep(owns_everything):
    period = pm.Period(start=T0 - timedelta(days=1), end=T0 + timedelta(days=1), granularity="week", label="w")
    rows = [
        _email(source="instantly", email_from="a.k@beaconli.com", email_message_id="<i1>"),
        _email(source="instantly", email_from="a.k@beaconli.com", email_message_id="<i2>"),
        _email(source="personal_email_sync", created_by_id=JACOB, email_from="prospect@acme.com",
               event_metadata={}),  # received mail
        _email(source="personal_email_sync", created_by_id=JACOB, email_from="annie@beacon.li",
               email_message_id="<cc>", event_metadata={}),  # Annie's mail, Jacob CC'd
        _email(source="personal_email_sync", created_by_id=JACOB, email_from="jacob@beacon.li",
               email_message_id="<j1>", event_metadata={}),
        _email(source="instantly", email_from="a.k@beaconli.com", event_metadata={"event_type": "reply_received"}),
    ]
    session = _QueuedSession(rows, USERS, ALIASES)

    counts = await pm.email_counts_by_rep(session, period)

    assert (counts[ANNIE].instantly, counts[ANNIE].manual, counts[ANNIE].replied) == (2, 0, 1)
    assert (counts[JACOB].manual, counts[JACOB].sent) == (1, 1)
    assert await pm.emails_sent_instantly(session, ANNIE, period) == 2  # cached per period


async def test_team_report_uses_grouped_counts_for_every_rep(monkeypatch):
    from app.services import team_activity_report as tar

    reps = [SimpleNamespace(id=ANNIE, name="Annie", role="sdr"), SimpleNamespace(id=JACOB, name="Jacob", role="ae")]

    class _Scalars:
        def all(self):
            return reps

    class _RepsResult:
        def scalars(self):
            return _Scalars()

    class _Session:
        async def execute(self, _stmt):
            return _RepsResult()

    async def fake_activity(_session, _period, rep_ids):
        return {rid: {"calls_made": 5, "calls_connected": 2, "linkedin_touches": 3} for rid in rep_ids}

    async def fake_emails(_session, _period):
        return {ANNIE: pm.RepEmailCounts(sent=4, manual=1, instantly=3, replied=2)}

    monkeypatch.setattr(pm, "rep_activity_counts", fake_activity)
    monkeypatch.setattr(pm, "email_counts_by_rep", fake_emails)

    report = await tar.build_team_activity_report(_Session(), T0.date(), T0.date())

    annie, jacob = report.rows
    assert (annie.emails_sent_instantly, annie.emails_replied_to, annie.linkedin_touches) == (3, 2, 3)
    assert (jacob.emails_sent_manual, jacob.emails_sent_instantly, jacob.calls_made) == (0, 0, 5)


async def test_team_numbers_are_one_grouped_pass_not_six_queries_per_rep(owns_everything):
    period = pm.Period(start=T0, end=T0 + timedelta(days=7), granularity="custom", label="w")
    statements = []
    row = SimpleNamespace(id=uuid4(), created_by_id=ANNIE, contact_id=None, deal_id=None, created_at=T0, unit="u1", is_call=True, connected=True, is_dial=True, is_linkedin=True, is_liw=True)

    class _Recording:
        info: dict = {}

        async def execute(self, stmt):
            statements.append(stmt)
            return _Result([row])

    session = _Recording()
    session.info = {}
    out = await pm.rep_activity_counts(session, period, [ANNIE, JACOB])

    assert len(statements) == 1  # one read for every rep and every figure
    assert out[ANNIE] == {"calls_made": 1, "calls_connected": 1, "linkedin_touches": 1}
    assert out[JACOB] == {"calls_made": 0, "calls_connected": 0, "linkedin_touches": 0}


# ── POST /activities fills the channel ───────────────────────────────────────


async def test_logging_a_linkedin_touch_records_its_medium(monkeypatch):
    from app.api.v1.endpoints import activities
    from app.models.activity import ActivityCreate

    captured = {}

    class FakeRepo:
        def __init__(self, _session):
            pass

        async def create(self, data):
            captured.update(data)
            return SimpleNamespace(contact_id=None, deal_id=None, id=uuid4())

    monkeypatch.setattr(activities, "ActivityRepository", FakeRepo)
    user = SimpleNamespace(id=ANNIE)

    await activities.create_activity(
        ActivityCreate(type="linkedin", content="Sent LinkedIn connect request"), None, user, None
    )

    assert captured["medium"] == "linkedin"
    assert captured["source"] == "manual"
