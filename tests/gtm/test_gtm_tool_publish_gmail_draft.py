"""Publish to a tool, the Gmail draft (B21-2): approval of a pitch makes one draft in its author's mailbox, nothing is ever sent by the CRM, and sent or replied is read from the thread. Gmail is a fake."""
from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime, timedelta
from email import message_from_bytes

import pytest
from sqlalchemy import text

from gtm.integrations import gmail_drafts
from gtm.modules.content import tool_publish_gmail_draft as adapter
from gtm.modules.content.tool_publish_registry import ADAPTERS, for_kind
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_prospect, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
SLOT = "marketing.mail_draft"
TOKEN = "ya29.secret-access-token-never-shown"
READ_ONLY = ["https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.settings.basic"]
TO = "dana@analyst.example"


class Answer:
    def __init__(self, status: int, body: dict | None = None) -> None:
        self.status_code, self._body = status, body or {}

    def json(self) -> dict:
        return self._body


class FakeGmail:
    """Gmail as the adapter uses it: drafts and threads only. Any send fails the test."""

    def __init__(self) -> None:
        self.drafts: dict[str, dict] = {}  # draft id -> {"raw", "thread"}
        self.threads: dict[str, list[dict]] = {}
        self.made: list[str] = []
        self.tokens: set[str] = set()

    async def send(self, *args, **kwargs):
        pytest.fail("The CRM must never send this mail.")

    async def refresh(self, *args, **kwargs):
        pytest.fail("The saved token is still good; nothing to refresh.")

    async def _call(self, method: str, path: str, access_token: str, doing: str, **kwargs) -> Answer:
        self.tokens.add(access_token)
        if "send" in path:
            pytest.fail(f"The CRM must never send this mail ({method} {path}).")
        if (method, path) == ("POST", "/drafts"):
            number = len(self.made) + 1
            draft, thread = f"r-{number}", f"t-{number}"
            self.made.append(draft)
            self.drafts[draft] = {"raw": kwargs["json"]["message"]["raw"], "thread": thread}
            self.threads[thread] = [{"id": f"m-{number}", "labelIds": ["DRAFT"], "internalDate": "1794000000000", "payload": {"headers": []}}]
            return Answer(200, {"id": draft, "message": {"id": f"m-{number}", "threadId": thread, "labelIds": ["DRAFT"]}})
        if method == "GET" and path.startswith("/drafts/"):
            return Answer(200, {"id": path.rsplit("/", 1)[1]}) if path.rsplit("/", 1)[1] in self.drafts else Answer(404)
        if method == "GET" and path.startswith("/threads/"):
            found = self.threads.get(path.rsplit("/", 1)[1])
            return Answer(200, {"messages": found}) if found is not None else Answer(404)
        pytest.fail(f"Not a call this adapter makes: {method} {path}")

    def message(self, draft: str = "r-1"):
        raw = self.drafts[draft]["raw"]
        return message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))

    def person_sends(self, draft: str = "r-1", to: str = TO, sender: str = "") -> None:
        thread = self.drafts.pop(draft)["thread"]
        self.threads[thread] = [{"id": "sent-1", "labelIds": ["SENT"], "internalDate": "1794000600000", "payload": {"headers": [{"name": "From", "value": sender}, {"name": "To", "value": to}]}}]

    def person_deletes(self, draft: str = "r-1") -> None:
        self.threads.pop(self.drafts.pop(draft)["thread"])


GMAIL = FakeGmail()


@pytest.fixture(autouse=True)
def _gmail(monkeypatch):
    GMAIL.__init__()
    monkeypatch.setattr(adapter, "gmail", lambda: GMAIL)


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _mailbox(session, user, scopes=None, address="maya@beacon.test"):
    tokens = {"token": TOKEN, "refresh_token": "refresh-secret", "scopes": scopes if scopes is not None else [*READ_ONLY, gmail_drafts.DRAFT_SCOPE], "expiry": (datetime.utcnow() + timedelta(days=30)).isoformat()}
    await session.execute(text(
        "INSERT INTO user_email_connections (id, user_id, email_address, token_data, backfill_completed, is_active, connected_at, updated_at) "
        "VALUES (:id, :u, :a, CAST(:t AS jsonb), true, true, now(), now())"
    ), {"id": uuid.uuid4(), "u": user, "a": address, "t": json.dumps(tokens)})  # fmt: skip


async def _on(api, db_session):
    _, head = await _marketer(db_session, "admin")
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"enabled": True})
    assert answer.status_code == 200, answer.text


async def _pitch(api, db_session, *, to: str | None = TO, subject: str | None = None, mailbox: bool = True, scopes=None):
    """A pitch by an author (with a mailbox unless told not), its details filled in, then approved by someone else."""
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    if mailbox:
        await _mailbox(db_session, author, scopes)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "A briefing on onboarding", "kind": "pitch", "body": "Hello Dana, could we brief you?", "approver_id": str(approver)})).json()["id"]
    given = {name: value for name, value in (("to", to), ("subject", subject)) if value is not None}
    if given:
        assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": given})).status_code == 200
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


async def _view(api, pid, headers) -> dict:
    return (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=headers)).json()


async def _piece(api, pid, headers) -> dict:
    return (await api.get(f"/api/v2/content-pieces/{pid}", headers=headers)).json()


async def _refresh(api, pid, headers) -> dict:
    answer = await api.post(f"/api/v2/content-pieces/{pid}/tool-publish-refresh", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_the_adapter_is_registered_for_pitches_with_no_button():
    found = for_kind("pitch")
    assert found is ADAPTERS[SLOT] is adapter.ADAPTER
    assert (found.first_state, found.actions, found.detail_names, found.setting_names) == ("staged", (), ("to", "subject"), ())


async def test_with_the_slot_off_approval_makes_no_draft(api, db_session):
    pid, mine = await _pitch(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["on"], view["state"], GMAIL.made, GMAIL.tokens) == (False, "none", [], set())


async def test_approval_makes_exactly_one_draft_and_sends_nothing(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session, subject="Briefing request")
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], view["actions"], view["note"]) == ("staged", "Draft in Gmail", [], None)
    assert (view["details"]["to"], view["details"]["from"], view["details"]["thread_id"]) == (TO, "maya@beacon.test", "t-1")
    assert GMAIL.made == ["r-1"]
    message = GMAIL.message()
    assert (message["To"], message["Subject"], "maya@beacon.test" in message["From"]) == (TO, "Briefing request", True)
    assert "could we brief you" in message.get_payload()
    assert (await _piece(api, pid, mine))["status"] == "approved"  # still the person's to send


async def test_the_subject_is_the_title_when_none_is_given(api, db_session):
    await _on(api, db_session)
    await _pitch(api, db_session)
    assert GMAIL.message()["Subject"] == "A briefing on onboarding"


@pytest.mark.parametrize("to", [None, "dana at analyst", "a@x.example, b@x.example"])
async def test_without_one_address_it_fails_in_plain_words_and_the_approval_stands(api, db_session, to):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session, to=to)
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], view["note"], [a["name"] for a in view["actions"]]) == ("failed", "No draft", "Say who it goes to first (one email address).", ["retry"])
    assert GMAIL.made == [] and (await _piece(api, pid, mine))["status"] == "approved"


@pytest.mark.parametrize("marked", [{"do_not_contact": True}, {"account_status": "dnd"}, {"sequence_status": "unsubscribed"}])
async def test_an_address_that_must_not_be_contacted_gets_no_draft(api, db_session, marked):
    await _on(api, db_session)
    await make_prospect(db_session, None, email="Dana@Analyst.example", **marked)
    pid, mine = await _pitch(api, db_session)
    view = await _view(api, pid, mine)
    assert view["state"] == "failed" and view["note"].startswith(f"No draft was made: {TO} has ")
    assert GMAIL.made == []


async def test_a_test_lead_or_a_marked_test_address_gets_no_draft_and_a_normal_address_still_does(api, db_session):
    await _on(api, db_session)
    await make_prospect(db_session, None, email="Dana@Analyst.example", lead_origin="marketing_test")  # a prospect made from a test lead
    pid, mine = await _pitch(api, db_session)
    view = await _view(api, pid, mine)
    assert view["state"] == "failed" and view["note"] == f"No draft was made: {TO} is a test lead."
    assert GMAIL.made == []
    marked = "marketing+zztest-acme@beacon.li"  # no prospect row at all: the address itself is the mark
    pid, mine = await _pitch(api, db_session, to=marked)
    view = await _view(api, pid, mine)
    assert view["state"] == "failed" and view["note"] == f"No draft was made: {marked} is a test lead."
    assert GMAIL.made == []
    pid, mine = await _pitch(api, db_session, to="kim@clean.example")  # an ordinary address is untouched
    assert (await _view(api, pid, mine))["state"] == "staged" and len(GMAIL.made) == 1


async def test_no_mailbox_and_no_draft_permission_are_said_plainly(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session, mailbox=False)
    assert ((await _view(api, pid, mine))["state"], (await _view(api, pid, mine))["note"]) == ("failed", "Its author has no mailbox connected to the CRM.")
    pid, mine = await _pitch(api, db_session, scopes=READ_ONLY)  # what the CRM asks for today
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"]) == ("failed", "This mailbox has to be connected again with permission to make drafts.")
    assert (await _piece(api, pid, mine))["status"] == "approved"
    assert GMAIL.made == [] and GMAIL.tokens == set()  # Gmail was never asked


async def test_while_the_draft_is_still_there_the_check_changes_nothing(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session)
    view = await _refresh(api, pid, mine)
    assert (view["state"], view["note"], view["live_at"]) == ("staged", None, None)
    assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json() == {"checked": 1, "changed": 0}
    assert GMAIL.made == ["r-1"] and (await _piece(api, pid, mine))["status"] == "approved"


async def test_sent_from_gmail_marks_the_piece_posted_with_who_it_went_to(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session)
    GMAIL.person_sends(sender="Maya <maya@beacon.test>", to=f"Dana Analyst <{TO}>")
    view = await _refresh(api, pid, mine)
    assert (view["state"], view["words"], view["note"], view["live_at"][:16]) == ("live", "Sent", f"Sent to {TO}", "2026-11-06T21:30")
    assert view["details"]["sent_message_id"] == "sent-1" and view["details"]["watch_until"] > datetime.utcnow().isoformat()
    piece = await _piece(api, pid, mine)
    assert (piece["status"], piece["posted_url"], piece["events"][-1]["kind"], piece["events"][-1]["body"]) == ("posted", None, "posted", f"Sent to {TO}")
    assert GMAIL.made == ["r-1"]


async def test_a_deleted_draft_fails_and_try_again_makes_a_new_one(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session)
    GMAIL.person_deletes()
    view = await _refresh(api, pid, mine)
    assert (view["state"], view["note"], [a["name"] for a in view["actions"]]) == ("failed", "The draft was deleted in Gmail. Try again makes a new one.", ["retry"])
    assert (await _piece(api, pid, mine))["status"] == "approved"
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"], view["details"]["thread_id"], GMAIL.made) == ("staged", None, "t-2", ["r-1", "r-2"])


async def test_an_answer_in_the_thread_is_noted_and_the_watch_ends(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session)
    GMAIL.person_sends(sender="maya@beacon.test")
    await _refresh(api, pid, mine)
    view = await _refresh(api, pid, mine)  # only their own mail in the thread: no answer yet
    assert "replied_at" not in view["details"] and view["details"]["watch_until"]
    GMAIL.threads["t-1"].append({"id": "in-1", "labelIds": ["INBOX", "UNREAD"], "internalDate": "1794003600000", "payload": {"headers": [{"name": "From", "value": f"Dana <{TO}>"}]}})
    assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json() == {"checked": 1, "changed": 1}  # the hourly check still reads a watched live piece
    view = await _view(api, pid, mine)
    assert (view["state"], view["details"]["replied_at"], view["details"]["watch_until"]) == ("live", "2026-11-06T22:20:00", None)
    assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json() == {"checked": 0, "changed": 0}  # no longer watched


async def test_the_token_is_used_for_gmail_and_shown_nowhere(api, db_session):
    await _on(api, db_session)
    pid, mine = await _pitch(api, db_session)
    GMAIL.person_sends(sender="maya@beacon.test")
    await _refresh(api, pid, mine)
    assert GMAIL.tokens == {TOKEN}
    stored = (await db_session.execute(text("SELECT coalesce(note, '') || details::text || coalesce(external_id, '') FROM content_tool_publishes"))).scalar_one()
    shown = json.dumps([await _view(api, pid, mine), await _piece(api, pid, mine)])
    assert TOKEN not in stored and TOKEN not in shown and "refresh-secret" not in stored + shown
    assert TOKEN not in repr(adapter.Mailbox(gmail=GMAIL, token=TOKEN, sender="maya@beacon.test"))


def test_the_connect_step_asks_for_the_draft_permission_and_still_has_what_it_had():
    from gtm.integrations import gmail, gmail_drafts

    assert gmail_drafts.DRAFT_SCOPE in gmail.SCOPES
    assert {"https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.settings.basic"} <= set(gmail.SCOPES)
    assert "https://mail.google.com/" not in gmail.SCOPES  # nothing broader than the draft permission was added
