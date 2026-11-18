"""Publish to a tool, Brevo newsletter, against a fake Brevo: a draft on approval and never two, a test to internal addresses only, Sent only when Brevo says so, a deleted draft, and replies counted from the reply mailbox. No network."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import httpx
import pytest
from sqlalchemy import text

from gtm.integrations import brevo_campaigns
from gtm.integrations.brevo_campaigns import BrevoCampaigns
from gtm.modules.content import tool_publish_brevo as brevo
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content.tool_publish import ToolSaysNo
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
SLOT = "marketing.email_publish"
SETTINGS = {"list_id": "7", "sender_name": "Beacon", "sender_email": "news@beacon.li", "reply_to": "hello@beacon.li", "test_addresses": ["me@beacon.li", "friend@gmail.com", "buyer@customer.com"]}
KEY = "xkeysib-not-a-real-key"


class FakeBrevo:
    def __init__(self) -> None:
        self.drafts: list[dict] = []
        self.tests: list[tuple[int, list[str]]] = []
        self.updates: list[tuple[int, dict]] = []
        self.templates: dict[int, dict | None] = {}
        self.campaigns: dict[int, dict] = {}

    async def create_draft(self, **given) -> int:
        self.drafts.append(given)
        number = 100 + len(self.drafts)
        self.campaigns[number] = {"id": number, "status": "draft", "subject": given["subject"]}
        return number

    async def template(self, template_id: int) -> dict | None:
        if template_id in self.templates:
            return self.templates[template_id]
        return {"id": template_id, "name": "Bulletin", "isActive": True, "htmlContent": "<html><h1>{{ params.TITLE }}</h1><div>{{ params.BODY }}</div><p>{{ params.SUBJECT }}</p></html>"}

    async def update_draft(self, campaign_id: int, **given) -> None:
        self.updates.append((campaign_id, given))
        if getattr(self, "after_update", None):
            self.after_update(campaign_id)  # a test can make Brevo change the campaign while the update is made

    async def send_test(self, campaign_id: int, addresses: list[str]) -> None:
        self.tests.append((campaign_id, list(addresses)))

    async def campaign(self, campaign_id: int) -> dict | None:
        return self.campaigns.get(campaign_id)


FAKE = FakeBrevo()


@pytest.fixture(autouse=True)
def _brevo(monkeypatch):
    FAKE.__init__()
    FAKE.after_update = None

    async def saved(session, tool, needed):
        assert (tool, needed) == ("brevo", ("api_key",))
        return {"api_key": KEY}

    monkeypatch.setattr(brevo, "values_for", saved)
    monkeypatch.setattr(brevo, "BrevoCampaigns", lambda key: FAKE)


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _approved(api, db_session, subject=None, body="Hello, see https://beacon.li/news"):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "November news", "kind": "newsletter", "body": body, "approver_id": str(approver)})).json()["id"]
    if subject:
        assert (await api.patch(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine, json={"details": {"subject": subject}})).status_code == 200
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


async def _on(api, db_session, **changed):
    _, head = await _marketer(db_session, "admin")
    settings = {name: value for name, value in {**SETTINGS, **changed}.items() if value is not None}
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": settings})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _row(session, pid):
    return await flow.row_of(session, uuid.UUID(pid))


async def _view(api, pid, mine):
    return (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()


async def _sent(api, db_session, mine, pid, **more):
    """A person sent it in Brevo, and the check has seen that."""
    FAKE.campaigns[101].update({"status": "sent", "sentDate": "2026-11-16T10:30:00.000+05:30", **more})
    assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json() == {"checked": 1, "changed": 1}
    return await _row(db_session, pid)


async def test_with_the_slot_off_approval_makes_nothing_in_brevo(api, db_session):
    pid, mine = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["on"], view["state"], view["actions"], FAKE.drafts) == (False, "none", [], [])


async def test_approval_makes_one_draft_for_the_list_and_the_piece_stays_approved(api, db_session):
    slot = await _on(api, db_session)
    assert (slot["tool"], slot["connected"], slot["why_not"]) == ("Brevo newsletter", True, None)
    pid, mine = await _approved(api, db_session, subject="What changed in November")
    row = await _row(db_session, pid)
    assert len(FAKE.drafts) == 1
    draft = FAKE.drafts[0]
    assert (draft["name"], draft["subject"], draft["list_id"], draft["sender_name"], draft["sender_email"], draft["reply_to"]) == ("November news", "What changed in November", 7, "Beacon", "news@beacon.li", "hello@beacon.li")
    assert "tag" not in draft and '<a href="https://beacon.li/news">https://beacon.li/news</a>' in draft["html"]  # the link as written, nothing added
    assert (row.state, row.external_id, row.details["campaign_id"], row.details["list_id"]) == ("staged", "101", 101, 7)
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], [a["name"] for a in view["actions"]], view["by_tool_only"]) == ("staged", "Draft in Brevo", ["test", "update"], True)
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"


async def test_the_subject_is_the_title_when_the_author_set_none(api, db_session):
    await _on(api, db_session, reply_to=None)
    await _approved(api, db_session)
    assert (FAKE.drafts[0]["subject"], FAKE.drafts[0]["reply_to"]) == ("November news", None)


async def test_a_second_approval_or_a_retry_never_makes_a_second_campaign(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    piece = await db_session.get(flow.Piece, uuid.UUID(pid))
    assert (await flow.on_approved(db_session, piece)).state == "staged"  # approval reached again: already staged
    row = await _row(db_session, pid)
    row.state, row.note = "failed", "Something went wrong after the draft was made."
    await db_session.flush()
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    assert ((await _view(api, pid, mine))["state"], row.external_id, len(FAKE.drafts)) == ("staged", "101", 1)


async def test_a_missing_list_is_a_plain_failure_and_the_approval_still_stands(api, db_session):
    slot = await _on(api, db_session, list_id=None)
    assert (slot["connected"], slot["why_not"]) == (False, "An admin needs to set the Brevo list on the Brevo newsletter slot.")
    pid, mine = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], view["note"], [a["name"] for a in view["actions"]]) == ("failed", "Not in Brevo", "An admin needs to set the Brevo list on the Brevo newsletter slot.", ["retry"])
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved" and FAKE.drafts == []


async def test_send_test_goes_to_internal_addresses_only(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/test", headers=mine)).status_code == 200
    assert FAKE.tests == [(101, ["me@beacon.li"])]  # the gmail.com and the customer's address are never sent
    view = await _view(api, pid, mine)
    assert (view["state"], view["details"]["test_sent_to"], "test_sent_at" in view["details"]) == ("staged", ["me@beacon.li"], True)
    assert not any(name in ("send", "send_now", "schedule") for name in (a["name"] for a in view["actions"]))  # no button sends it to the list


async def test_send_test_with_only_outside_addresses_sends_nothing(api, db_session):
    await _on(api, db_session, test_addresses=["friend@gmail.com", "buyer@customer.com"])
    pid, mine = await _approved(api, db_session)
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/test", headers=mine)
    view = await _view(api, pid, mine)
    assert (FAKE.tests, view["state"], view["note"]) == ([], "staged", "No internal test address is set on the slot.")  # a refused test is a note; the draft stays
    assert await brevo.internal_only(db_session, ["Me <me@beacon.li>", "x@beacon.li.evil.com", "me@beacon.li"]) == ["me@beacon.li"]


async def test_it_is_sent_only_when_brevo_says_so_and_the_share_link_is_its_address(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    for status in ("draft", "queued", "in_process"):
        FAKE.campaigns[101]["status"] = status
        await flow.check_all(db_session)
        assert ((await _view(api, pid, mine))["state"], (await _row(db_session, pid)).details["brevo_status"]) == ("staged", status)
    row = await _sent(api, db_session, mine, pid, shareLink="https://my.brevo.example/share/abc", statistics={"globalStats": {"sent": 0}, "campaignStats": [{"listId": 7, "sent": 420}]})
    assert (row.state, row.live_at, row.details["recipients"], row.details["sent_subject"]) == ("live", datetime(2026, 11, 16, 5, 0), 420, "November news")
    assert datetime.fromisoformat(row.details["watch_until"]) > row.checked_at
    piece = (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()
    assert (piece["status"], piece["posted_url"]) == ("posted", "https://my.brevo.example/share/abc")
    assert (await _view(api, pid, mine))["words"] == "Sent"


async def test_sent_with_no_share_link_is_posted_with_no_address(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    await _sent(api, db_session, mine, pid)
    piece = (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()
    assert (piece["status"], piece["posted_url"], piece["events"][-1]["kind"]) == ("posted", None, "posted")


async def test_a_deleted_draft_fails_and_try_again_makes_a_fresh_one(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    FAKE.campaigns.clear()  # someone deleted the draft in Brevo
    await flow.check_all(db_session)
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"], [a["name"] for a in view["actions"]]) == ("failed", "The draft is no longer in Brevo. Try again makes a new one.", ["retry"])
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    row = await _row(db_session, pid)
    assert (row.state, row.external_id, len(FAKE.drafts)) == ("staged", "102", 2)


async def test_replies_in_the_reply_mailbox_are_counted_after_it_is_sent(api, db_session, monkeypatch):
    asked: list[tuple[str, str]] = []

    async def token(session, address, now):
        return "tok" if address == "hello@beacon.li" else None

    async def found(gmail, access_token, query, limit=2000):
        asked.append((access_token, query))
        return ["m1", "m2", "m3"]

    monkeypatch.setattr(brevo, "reply_token", token)
    monkeypatch.setattr(brevo.gmail_search, "message_ids", found)
    await _on(api, db_session, reply_mailbox="hello@beacon.li")
    pid, mine = await _approved(api, db_session)
    await _sent(api, db_session, mine, pid)
    assert asked == []  # nothing is read before it is sent
    assert (await flow.check_all(db_session))["checked"] == 1  # live, and watched for two weeks
    row = await _row(db_session, pid)
    assert (row.state, row.details["replies"], "replies_checked_at" in row.details) == ("live", 3, True)
    assert asked == [("tok", 'in:inbox subject:"Re: November news" after:1794805200')]


async def test_a_reply_mailbox_that_is_not_connected_is_a_note_and_nothing_fails(api, db_session):
    await _on(api, db_session, reply_mailbox="nobody-connected@beacon.li")
    pid, mine = await _approved(api, db_session)
    await _sent(api, db_session, mine, pid)
    await flow.check_all(db_session)
    view = await _view(api, pid, mine)
    assert (view["state"], view["details"]["replies_note"], "replies" in view["details"]) == ("live", "The reply mailbox isn't connected, so replies are not counted.", False)
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "posted"


async def test_the_client_only_drafts_tests_and_reads_and_never_shows_the_key():
    public = {name for name in dir(BrevoCampaigns) if not name.startswith("_")}
    assert public == {"create_draft", "update_draft", "template", "send_test", "campaign"}
    assert not any(word in name.lower() for name in dir(BrevoCampaigns) for word in ("sendnow", "send_now", "schedule", "status"))
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/v3/emailCampaigns":
            return httpx.Response(201, json={"id": 55})
        if request.url.path.endswith("/sendTest") and "/58/" not in request.url.path:  # 58 is the campaign Brevo refuses a test for (the last answer below)
            return httpx.Response(204)
        if request.url.path == "/v3/emailCampaigns/55":
            return httpx.Response(200, json={"id": 55, "status": "draft"})
        if request.url.path == "/v3/emailCampaigns/56":
            return httpx.Response(404, json={"code": "document_not_found", "message": "Campaign ID does not exist"})
        if request.url.path == "/v3/emailCampaigns/57":
            return httpx.Response(401, json={"code": "unauthorized", "message": f"Key {KEY} not found"})
        return httpx.Response(400, json={"code": "invalid_parameter", "message": f"Bad call made with {KEY}"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = BrevoCampaigns(KEY, http)
        assert await client.create_draft(name="N", subject="S", html="<div>Hi</div>", sender_name="Beacon", sender_email="news@beacon.li", list_id=7, reply_to="hello@beacon.li", tag="k1") == 55
        sent = json.loads(seen[0].content)
        assert sent == {"name": "N", "subject": "S", "sender": {"name": "Beacon", "email": "news@beacon.li"}, "htmlContent": "<div>Hi</div>", "recipients": {"listIds": [7]}, "replyTo": "hello@beacon.li", "tag": "k1"}
        assert "scheduledAt" not in sent and seen[0].headers["api-key"] == KEY and str(seen[0].url).startswith(brevo_campaigns.BASE)
        await client.send_test(55, ["me@beacon.li"])
        assert (seen[1].url.path, json.loads(seen[1].content)) == ("/v3/emailCampaigns/55/sendTest", {"emailTo": ["me@beacon.li"]})
        assert (await client.campaign(55))["status"] == "draft" and await client.campaign(56) is None
        for call, words in ((client.campaign(57), "Brevo refused the key saved in Settings, Integrations."), (client.send_test(58, ["me@beacon.li"]), "Brevo couldn't send the test (400): Bad call made with [key]")):
            with pytest.raises(ToolSaysNo) as refused:
                await call
            assert str(refused.value) == words and KEY not in str(refused.value)
    assert {(r.method, r.url.path.rsplit("/", 1)[-1]) for r in seen} <= {("POST", "emailCampaigns"), ("POST", "sendTest"), ("GET", "55"), ("GET", "56"), ("GET", "57")}

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route with {KEY}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        with pytest.raises(ToolSaysNo) as unreachable:
            await BrevoCampaigns(KEY, http).campaign(1)
    assert str(unreachable.value) == "Brevo couldn't read the campaign: it couldn't be reached." and unreachable.value.__cause__ is None


async def _newsletter(db_session, piece_id, **delivery):
    """A newsletter (a newsletter-kind content sequence with one run that started this piece) and its delivery settings."""
    sequence, run = uuid.uuid4(), uuid.uuid4()
    await db_session.execute(text("INSERT INTO content_sequences (id, name, piece_kind, rhythm, start_date, status) VALUES (:s, 'The Beacon Bulletin', 'newsletter', 'monthly', '2026-11-01', 'approved')"), {"s": sequence})
    await db_session.execute(text("INSERT INTO content_sequence_runs (id, sequence_id, period_start, piece_id) VALUES (:r, :s, '2026-11-01', :p)"), {"r": run, "s": sequence, "p": uuid.UUID(piece_id)})
    columns = {"list_id": None, "sender_name": None, "sender_email": None, "reply_to": None, "test_addresses": "[]", "reply_mailbox": None, **delivery}
    await db_session.execute(text("INSERT INTO content_newsletters (id, sequence_id, list_id, sender_name, sender_email, reply_to, test_addresses, reply_mailbox) VALUES (:id, :s, :list_id, :sender_name, :sender_email, :reply_to, CAST(:test_addresses AS jsonb), :reply_mailbox)"), {"id": uuid.uuid4(), "s": sequence, **columns})
    await db_session.flush()


async def _approve_newsletter_piece(api, db_session, **delivery):
    """Approve a newsletter piece, with its newsletter row made before approval (a run started the piece)."""
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Bulletin", "kind": "newsletter", "body": "Hello", "approver_id": str(approver)})).json()["id"]
    await _newsletter(db_session, pid, **delivery)
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine


async def test_a_newsletter_makes_its_draft_on_its_own_list_and_sender(api, db_session):
    await _on(api, db_session)
    await _approve_newsletter_piece(api, db_session, list_id=15, sender_name="The Beacon Bulletin", sender_email="bulletin@beacon.li")
    draft = FAKE.drafts[0]
    assert (draft["list_id"], draft["sender_name"], draft["sender_email"], draft["reply_to"]) == (15, "The Beacon Bulletin", "bulletin@beacon.li", "hello@beacon.li")  # reply-to is the slot's: the newsletter left it empty


async def test_a_newsletter_with_only_a_list_uses_the_slots_sender(api, db_session):
    await _on(api, db_session)
    await _approve_newsletter_piece(api, db_session, list_id=11)
    draft = FAKE.drafts[0]
    assert (draft["list_id"], draft["sender_name"], draft["sender_email"]) == (11, "Beacon", "news@beacon.li")


async def test_a_newsletter_alone_can_supply_the_list_and_sender_the_slot_lacks(api, db_session):
    await _on(api, db_session, list_id=None, sender_name=None, sender_email=None)
    await _approve_newsletter_piece(api, db_session, list_id=15, sender_name="Bulletin", sender_email="b@beacon.li")
    assert [(d["list_id"], d["sender_email"]) for d in FAKE.drafts] == [(15, "b@beacon.li")]


async def test_two_newsletters_make_their_drafts_on_their_own_lists(api, db_session):
    await _on(api, db_session)
    await _approve_newsletter_piece(api, db_session, list_id=11)
    await _approve_newsletter_piece(api, db_session, list_id=15)
    await _approved(api, db_session)  # no newsletter: the slot's list
    assert [d["list_id"] for d in FAKE.drafts] == [11, 15, 7]


async def test_a_newsletters_test_goes_to_its_own_internal_addresses_only(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approve_newsletter_piece(api, db_session, test_addresses=json.dumps(["editor@beacon.li", "outsider@gmail.com"]))
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/test", headers=mine)).status_code == 200
    assert FAKE.tests == [(101, ["editor@beacon.li"])]


async def test_changing_a_newsletters_list_later_never_moves_a_draft_that_exists(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approve_newsletter_piece(api, db_session, list_id=11)
    await db_session.execute(text("UPDATE content_newsletters SET list_id = 15"))
    piece = await db_session.get(flow.Piece, uuid.UUID(pid))
    assert (await flow.on_approved(db_session, piece)).state == "staged"
    assert len(FAKE.drafts) == 1 and FAKE.drafts[0]["list_id"] == 11


async def _sequence(db_session, kind="newsletter", name="The Beacon Bulletin"):
    sequence = uuid.uuid4()
    await db_session.execute(text("INSERT INTO content_sequences (id, name, piece_kind, rhythm, start_date, status) VALUES (:s, :n, :k, 'monthly', '2026-11-01', 'approved')"), {"s": sequence, "n": name, "k": kind})
    await db_session.flush()
    return sequence


async def test_an_admin_sets_a_newsletters_list_and_sender_and_everyone_in_marketing_reads_it(api, db_session):
    sequence = await _sequence(db_session)
    _, head = await _marketer(db_session, "admin")
    _, member = await _marketer(db_session)
    listed = (await api.get("/api/v2/content-pieces/publish-slots/newsletters", headers=member)).json()
    assert [(n["name"], n["rhythm"], n["delivery"]["list_id"]) for n in listed] == [("The Beacon Bulletin", "monthly", None)]
    body = {"list_id": 15, "sender_name": "The Beacon Bulletin", "sender_email": "bulletin@beacon.li", "reply_to": None, "test_addresses": ["a@beacon.li", "a@beacon.li", ""], "reply_mailbox": None}
    saved = await api.put(f"/api/v2/content-pieces/publish-slots/newsletters/{sequence}", headers=head, json=body)
    assert saved.status_code == 200 and saved.json()["delivery"]["test_addresses"] == ["a@beacon.li"]
    again = (await api.get("/api/v2/content-pieces/publish-slots/newsletters", headers=member)).json()
    assert (again[0]["delivery"]["list_id"], again[0]["delivery"]["sender_email"]) == (15, "bulletin@beacon.li")
    cleared = await api.put(f"/api/v2/content-pieces/publish-slots/newsletters/{sequence}", headers=head, json={})
    assert cleared.json()["delivery"]["list_id"] is None  # an empty value clears it: the slot's is used again


async def test_only_an_admin_changes_a_newsletter_and_only_a_newsletter_and_the_slot_is_untouched(api, db_session):
    await _on(api, db_session)
    sequence, other = await _sequence(db_session), await _sequence(db_session, kind="post", name="Weekly post")
    _, head = await _marketer(db_session, "admin")
    _, member = await _marketer(db_session)
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/newsletters/{sequence}", headers=member, json={"list_id": 15})).status_code == 403
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/newsletters/{other}", headers=head, json={"list_id": 15})).status_code == 422
    for bad in ({"list_id": 0}, {"sender_email": "not an address"}, {"test_addresses": ["a@b.com, c@d.com"]}):
        assert (await api.put(f"/api/v2/content-pieces/publish-slots/newsletters/{sequence}", headers=head, json=bad)).status_code == 422
    slots = (await api.get("/api/v2/content-pieces/publish-slots", headers=member)).json()
    assert [s["settings"]["list_id"] for s in slots if s["key"] == SLOT] == ["7"]


async def test_an_admin_creates_a_newsletter_in_one_step_a_draft_with_its_own_list_and_nothing_sent(api, db_session):
    _, head = await _marketer(db_session, "admin")
    _, member = await _marketer(db_session)
    owner, _ = await _marketer(db_session)
    body = {"name": "The Beacon Bulletin", "cadence": "monthly", "start_date": "2026-12-01", "channel": "Newsletter", "owner_id": str(owner), "delivery": {"list_id": 159, "sender_name": "Beacon.li", "sender_email": "marketing@beacon.li"}}
    assert (await api.post("/api/v2/content-pieces/publish-slots/newsletters", headers=member, json=body)).status_code == 403
    made = await api.post("/api/v2/content-pieces/publish-slots/newsletters", headers=head, json=body)
    assert made.status_code == 201, made.text
    item = made.json()
    assert (item["name"], item["rhythm"], item["status"], item["delivery"]["list_id"], item["delivery"]["sender_email"]) == ("The Beacon Bulletin", "monthly", "draft", 159, "marketing@beacon.li")
    row = (await db_session.execute(text("SELECT s.piece_kind, s.owner_id, s.interval_days, (SELECT count(*) FROM content_sequence_runs r WHERE r.sequence_id = s.id) FROM content_sequences s WHERE s.id = :i"), {"i": uuid.UUID(item["sequence_id"])})).first()
    assert (row[0], row[1], row[2], row[3]) == ("newsletter", owner, None, 0)  # no run, so no task and no piece yet
    listed = (await api.get("/api/v2/content-pieces/publish-slots/newsletters", headers=member)).json()
    assert [n["name"] for n in listed] == ["The Beacon Bulletin"]
    assert FAKE.drafts == []


async def test_a_fortnightly_newsletter_is_every_14_days_and_a_custom_one_needs_its_days(api, db_session):
    _, head = await _marketer(db_session, "admin")
    base = {"name": "Fortnightly", "start_date": "2026-12-01", "channel": "Newsletter"}
    two = await api.post("/api/v2/content-pieces/publish-slots/newsletters", headers=head, json={**base, "cadence": "fortnightly"})
    assert two.status_code == 201 and two.json()["interval_days"] == 14
    bad = await api.post("/api/v2/content-pieces/publish-slots/newsletters", headers=head, json={**base, "name": "Odd", "cadence": "custom"})
    assert bad.status_code == 422
    bad = await api.post("/api/v2/content-pieces/publish-slots/newsletters", headers=head, json={**base, "name": "Mail", "cadence": "weekly", "delivery": {"sender_email": "nope"}})
    assert bad.status_code == 422


async def test_the_draft_is_made_without_a_tag_and_a_tag_refusal_is_retried_once_without_it():
    seen: list[dict] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if "tag" in body:
            return httpx.Response(405, json={"code": "method_not_allowed", "message": "You are not allowed to avail tag option for your campaign"})
        return httpx.Response(201, json={"id": 77})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = BrevoCampaigns(KEY, http)
        args = dict(name="N", subject="S", html="<p>Hi</p>", sender_name="Beacon", sender_email="news@beacon.li", list_id=7)
        assert await client.create_draft(**args) == 77 and "tag" not in seen[-1]  # nothing asks for a tag by default
        seen.clear()
        assert await client.create_draft(**args, tag="k1") == 77  # a caller that does ask: refused once, retried once without it
        assert ["tag" in body for body in seen] == [True, False]


async def test_a_405_that_is_not_about_the_tag_is_not_retried():
    calls: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(405, json={"code": "method_not_allowed", "message": "Something else is not allowed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        with pytest.raises(ToolSaysNo):
            await BrevoCampaigns(KEY, http).create_draft(name="N", subject="S", html="x", sender_name="B", sender_email="b@beacon.li", list_id=7, tag="k1")
    assert calls == [1]


def test_a_first_line_that_repeats_the_subject_is_dropped_from_the_body_and_nothing_else_is():
    assert brevo.body_text("Subject: What changed in November\n\nHello team,\nSee below.") == "Hello team,\nSee below."
    assert brevo.body_text("\n  **Subject:** What changed\nHello") == "Hello"
    assert brevo.body_text("SUBJECT : Big news\r\n\r\nHi") == "Hi"  # Windows line breaks too
    assert brevo.body_text("Hello\n\nSubject: stays, it is not the first line") == "Hello\n\nSubject: stays, it is not the first line"
    assert brevo.body_text("Subjects we cover this month:\n- a") == "Subjects we cover this month:\n- a"
    assert brevo.body_text("Subject line tips are inside.") == "Subject line tips are inside."
    assert brevo.body_text("") == ""


async def test_the_draft_html_has_no_subject_line_and_the_subject_goes_on_its_own(api, db_session):
    await _on(api, db_session)
    await _approved(api, db_session, subject="What changed in November", body="Subject: What changed in November\n\nHello, see https://beacon.li/news")
    draft = FAKE.drafts[0]
    assert draft["subject"] == "What changed in November" and "Subject:" not in draft["html"] and "Hello" in draft["html"]


async def test_a_body_that_is_only_a_subject_line_is_a_plain_no_text_failure(api, db_session):
    await _on(api, db_session)
    await _approved(api, db_session, body="Subject: Just a subject")
    assert FAKE.drafts == []


async def test_with_a_template_its_html_is_read_and_filled_and_the_campaign_is_made_with_html_and_no_template_id(api, db_session):
    await _on(api, db_session, template_id="12")
    pid, mine = await _approved(api, db_session, subject="What <changed>", body="Subject: What changed\n\nHello **team**")
    draft = FAKE.drafts[0]
    assert draft["list_id"] == 7 and "template_id" not in draft and "params" not in draft  # Brevo does not fill params for a campaign: nothing is left for it to fill
    html = draft["html"]
    assert "{{" not in html and "<strong>team</strong>" in html and "Subject:" not in html
    assert "<h1>November news</h1>" in html and "<p>What &lt;changed&gt;</p>" in html  # the subject and title are escaped
    assert (await _row(db_session, pid)).details["template_id"] == 12


async def test_a_template_with_no_body_place_or_inactive_or_missing_is_a_plain_failure_and_nothing_is_made(api, db_session):
    await _on(api, db_session, template_id="12")
    for template, words in (
        ({"id": 12, "isActive": True, "htmlContent": "<p>No place here</p>"}, "Template 12 has no {{ params.BODY }} place"),
        ({"id": 12, "isActive": False, "htmlContent": "{{ params.BODY }}"}, "Template 12 is inactive in Brevo: activate it"),
        (None, "Template 12 was not found in Brevo"),
    ):
        FAKE.templates[12] = template
        pid, mine = await _approved(api, db_session)
        view = await _view(api, pid, mine)
        assert FAKE.drafts == [] and view["state"] == "failed" and words in view["note"]
        assert [a["name"] for a in view["actions"]] == ["retry"]  # the button stays for when the cause is fixed
    FAKE.templates.clear()  # the template is fixed in Brevo: Try again makes the draft
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)).status_code == 200
    assert len(FAKE.drafts) == 1 and (await _view(api, pid, mine))["state"] == "staged"


async def test_a_template_that_is_not_a_number_is_a_plain_failure_and_none_means_plain_html(api, db_session):
    await _on(api, db_session, template_id="abc")
    await _approved(api, db_session)
    assert FAKE.drafts == []
    FAKE.__init__()
    pid, _ = await _approved(api, db_session)  # still the bad template on the slot
    assert FAKE.drafts == []


async def test_update_the_draft_re_reads_the_template_and_pushes_html_only_while_it_is_a_draft(api, db_session):
    await _on(api, db_session, template_id="12")
    pid, mine = await _approved(api, db_session, subject="First")
    piece = await db_session.get(flow.Piece, uuid.UUID(pid))
    piece.body = "Edited text for the issue"
    await db_session.flush()
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)).status_code == 200
    number, given = FAKE.updates[0]
    assert number == 101 and given["subject"] == "First" and "Edited text" in given["html"] and "{{" not in given["html"] and "params" not in given
    FAKE.campaigns[101]["status"] = "queued"  # a person scheduled it in Brevo
    refused = await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    assert refused.status_code == 200 and len(FAKE.updates) == 1
    view = await _view(api, pid, mine)
    assert view["state"] == "staged" and "no longer a draft in Brevo (queued)" in view["note"]  # a note, the draft stays where it is


async def test_update_the_draft_without_a_template_sends_html_and_a_gone_draft_is_said(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)).status_code == 200
    assert "html" in FAKE.updates[0][1] and "params" not in FAKE.updates[0][1]
    FAKE.campaigns.pop(101)
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    assert (await _view(api, pid, mine))["state"] == "staged" and len(FAKE.updates) == 1


async def test_the_client_makes_a_template_campaign_without_html_updates_only_what_it_is_given_and_reads_templates():
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"id": 90})
        if request.method == "PUT":
            return httpx.Response(204)
        return httpx.Response(404, json={"message": "Template not found"}) if request.url.path.endswith("/999") else httpx.Response(200, json={"id": 12, "name": "Bulletin", "isActive": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = BrevoCampaigns(KEY, http)
        assert await client.create_draft(name="N", subject="S", html="<p>ignored</p>", sender_name="B", sender_email="b@beacon.li", list_id=7, template_id=12, params={"BODY": "<p>x</p>"}) == 90
        sent = json.loads(seen[0].content)
        assert sent["templateId"] == 12 and sent["params"] == {"BODY": "<p>x</p>"} and "htmlContent" not in sent and "scheduledAt" not in sent
        await client.update_draft(90, params={"BODY": "<p>y</p>"})
        assert (seen[1].method, seen[1].url.path, json.loads(seen[1].content)) == ("PUT", "/v3/emailCampaigns/90", {"params": {"BODY": "<p>y</p>"}})
        assert (await client.template(12))["name"] == "Bulletin" and await client.template(999) is None


async def test_after_the_update_brevo_is_read_again_and_a_campaign_that_is_no_longer_a_draft_is_not_called_updated(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    FAKE.after_update = lambda number: FAKE.campaigns[number].update(status="queued")  # scheduled in Brevo while we updated it
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)).status_code == 200
    view = await _view(api, pid, mine)
    assert "After the update Brevo shows the campaign as queued" in view["note"] and "draft_updated_at" not in view["details"]
    assert view["state"] == "staged" and "update" not in [a["name"] for a in view["actions"]]  # the button is gone


async def test_a_campaign_gone_after_the_update_is_said_and_the_button_hides(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    FAKE.after_update = lambda number: FAKE.campaigns.pop(number)
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    view = await _view(api, pid, mine)
    assert "no longer has the campaign after the update" in view["note"] and "update" not in [a["name"] for a in view["actions"]]


async def test_a_clean_update_says_updated_and_keeps_the_button_and_a_scheduled_draft_loses_it_at_the_hourly_check(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    view = await _view(api, pid, mine)
    assert "draft_updated_at" in view["details"] and view["note"] is None and "update" in [a["name"] for a in view["actions"]]
    FAKE.campaigns[101]["status"] = "queued"
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)
    assert "update" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]


async def test_a_plain_draft_cannot_become_a_template_one_so_update_says_so_and_create_again_makes_a_new_draft_from_the_template(api, db_session):
    await _on(api, db_session)  # no template yet
    pid, mine = await _approved(api, db_session)
    assert FAKE.drafts[0].get("template_id") is None
    await _on(api, db_session, template_id="61")  # the admin sets the template AFTER the draft was made
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    view = await _view(api, pid, mine)
    assert FAKE.updates == [] and "made before the Brevo template was set" in view["note"]  # nothing was pushed to the old draft
    assert [a["name"] for a in view["actions"]] == ["test", "recreate", "update"]
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/recreate", headers=mine)).status_code == 200
    assert len(FAKE.drafts) == 2 and "template_id" not in FAKE.drafts[1] and "{{" not in FAKE.drafts[1]["html"] and "Hello" in FAKE.drafts[1]["html"]
    row = await _row(db_session, pid)
    assert (row.external_id, row.details["previous_campaign_id"], row.details["template_id"]) == ("102", 101, 61)
    assert FAKE.campaigns[101]["status"] == "draft"  # the old campaign is untouched
    view = await _view(api, pid, mine)
    assert view["note"] is None and [a["name"] for a in view["actions"]] == ["test", "update"]  # recreate is gone, update works on the template draft
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    assert FAKE.updates[0][0] == 102 and "{{" not in FAKE.updates[0][1]["html"]


async def test_the_hourly_check_flags_a_plain_draft_once_the_slot_has_a_template_and_a_draft_made_with_one_is_never_flagged(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    await _on(api, db_session, template_id="61")
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)
    assert "recreate" in [a["name"] for a in (await _view(api, pid, mine))["actions"]]
    pid2, mine2 = await _approved(api, db_session)  # made WITH the template
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine2)
    assert "recreate" not in [a["name"] for a in (await _view(api, pid2, mine2))["actions"]]


async def test_create_again_is_refused_when_the_slot_has_no_template(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    row = await _row(db_session, pid)
    row.details = {**row.details, "template_stale": True}
    await db_session.flush()
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/recreate", headers=mine)
    assert len(FAKE.drafts) == 1 and "No Brevo template is set" in (await _view(api, pid, mine))["note"]


async def test_a_brevo_draft_links_to_its_campaign_in_brevo_and_an_old_staged_row_gets_the_link_at_the_next_check(api, db_session):
    await _on(api, db_session)
    pid, mine = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["details"]["campaign_id"], view["details"]["campaign_url"], view["url"]) == (101, "https://app.brevo.com/marketing-campaign/edit/101", None)  # the share address stays for a SENT campaign only
    row = await _row(db_session, pid)
    row.details = {k: v for k, v in row.details.items() if k != "campaign_url"}  # a row staged before the link existed
    await db_session.flush()
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)
    assert (await _view(api, pid, mine))["details"]["campaign_url"] == "https://app.brevo.com/marketing-campaign/edit/101"


async def test_create_the_draft_again_shows_at_once_for_a_draft_made_before_the_template_without_a_refusal_first(api, db_session):
    await _on(api, db_session)  # no template
    pid, mine = await _approved(api, db_session)
    assert "recreate" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]
    await _on(api, db_session, template_id="61")  # the template is set afterwards
    assert "recreate" in [a["name"] for a in (await _view(api, pid, mine))["actions"]]  # no Update press and no hourly check needed
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/recreate", headers=mine)).status_code == 200
    assert "recreate" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]] and len(FAKE.drafts) == 2
    FAKE.campaigns[102]["status"] = "queued"  # and never once Brevo no longer shows a draft
    await _on(api, db_session)
    await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)
    assert "recreate" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]


async def test_a_draft_made_by_the_first_template_route_is_not_rendered_so_create_again_shows_and_update_says_so(api, db_session):
    await _on(api, db_session, template_id="61")
    pid, mine = await _approved(api, db_session)
    assert (await _row(db_session, pid)).details["rendered"] is True
    assert "recreate" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]  # made from the rendered template: nothing to redo
    row = await _row(db_session, pid)
    row.details = {k: v for k, v in row.details.items() if k != "rendered"}  # like campaign 62: a template id was stored, but Brevo never filled the params
    await db_session.flush()
    assert "recreate" in [a["name"] for a in (await _view(api, pid, mine))["actions"]]
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/update", headers=mine)
    assert FAKE.updates == [] and "made before the Brevo template was set" in (await _view(api, pid, mine))["note"]
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/recreate", headers=mine)).status_code == 200
    assert (await _row(db_session, pid)).details["rendered"] is True and "recreate" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]
