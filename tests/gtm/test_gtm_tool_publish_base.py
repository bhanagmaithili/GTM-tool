"""Publish to a tool (X-2), the shared base, against a made-up tool: off by default, ready or staged then live, one person's click, the check, and no Mark as posted by hand while the tool reports."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.content import tool_publish as rules
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content.tool_publish import Action, Adapter, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_registry import ADAPTERS
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
SLOT = "marketing.social_publish"


class FakeTool:
    def __init__(self) -> None:
        self.posts: list[str] = []
        self.sent = False
        self.refuse = False

    async def post(self, text_: str) -> str:
        if self.refuse:
            raise ToolSaysNo("The tool refused the post.")
        self.posts.append(text_)
        return f"https://tool.example/posts/{len(self.posts)}"


TOOL = FakeTool()


async def _connect(session, piece, settings, now):
    if settings.get("page") != "1":
        raise NotConnected("This tool's connection is missing: page.")
    return TOOL


async def _post(call, piece, row):
    return Outcome(state="live", url=await call.client.post(piece.body), external_id="p1")


async def _draft(call, piece, row):
    return Outcome(state="staged", external_id="d1")


async def _check(call, piece, row):
    return Outcome(state="live", note="Sent") if call.client.sent else None


def _adapter(first: str) -> Adapter:
    return Adapter(slot=SLOT, label="Made-up tool", kinds=("post",), first_state=first, connect=_connect, check=_check, start=_draft if first == "staged" else None,
                   actions=(Action("post", "Post", ("ready",), _post, who="author_only"),) if first == "ready" else (), setting_names=("page",), words={"ready": "Ready to post", "live": "Posted"})  # fmt: skip


@pytest.fixture(autouse=True)
def _tool(monkeypatch):
    TOOL.__init__()
    monkeypatch.setitem(ADAPTERS, SLOT, _adapter("ready"))


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _approved(api, db_session, kind="post"):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Launch post", "kind": kind, "body": "Hello", "approver_id": str(approver)})).json()["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine, theirs


async def _on(api, db_session, settings=None):
    admin, head = await _marketer(db_session, "admin")
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": settings if settings is not None else {"page": "1"}})
    assert answer.status_code == 200, answer.text
    return head


async def test_every_slot_is_seeded_off_and_approval_changes_nothing(api, db_session):
    assert (await db_session.execute(text("SELECT count(*), bool_or(enabled) FROM content_publish_slots"))).one() == (6, False)
    pid, mine, _ = await _approved(api, db_session)
    view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
    assert (view["on"], view["state"], view["actions"], view["by_tool_only"]) == (False, "none", [], False)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).status_code == 409
    assert (await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://example.com/by-hand"})).status_code == 200  # by hand, as before
    assert TOOL.posts == []


async def test_only_an_admin_switches_a_slot_and_only_known_settings_are_kept(api, db_session):
    _, mine = await _marketer(db_session)
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=mine, json={"enabled": True})).status_code == 403
    head = await _on(api, db_session)
    assert (await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"settings": {"api_key": "x"}})).status_code == 422
    listed = (await api.get("/api/v2/content-pieces/publish-slots", headers=mine)).json()
    assert [(s["key"], s["enabled"], s["settings"]) for s in listed if s["key"] == SLOT] == [(SLOT, True, {"page": "1"})]
    assert all(not s["enabled"] for s in listed if s["key"] != SLOT)


async def test_ready_then_the_authors_click_posts_once_and_marks_it_posted(api, db_session):
    await _on(api, db_session)
    pid, mine, theirs = await _approved(api, db_session)
    view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
    assert (view["state"], view["words"], [a["name"] for a in view["actions"]], view["by_tool_only"]) == ("ready", "Ready to post", ["post"], True)
    assert TOOL.posts == []  # approval alone posts nothing
    assert (await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://example.com/x"})).status_code == 409
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=theirs)).status_code == 403  # not its author
    done = (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()
    assert (done["status"], done["posted_url"], TOOL.posts) == ("posted", "https://tool.example/posts/1", ["Hello"])
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).status_code == 409  # only once
    assert TOOL.posts == ["Hello"]


async def test_a_refusal_is_kept_as_failed_and_can_be_tried_again(api, db_session):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session)
    TOOL.refuse = True
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()["status"] == "approved"
    view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
    assert (view["state"], view["note"], [a["name"] for a in view["actions"]]) == ("failed", "The tool refused the post.", ["retry"])
    TOOL.refuse = False
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)
    assert (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()["state"] == "ready"


async def test_a_staged_tool_goes_live_only_when_the_check_sees_it(api, db_session, monkeypatch):
    monkeypatch.setitem(ADAPTERS, SLOT, _adapter("staged"))
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session)
    assert (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()["state"] == "staged"
    assert (await flow.check_all(db_session)) == {"checked": 1, "changed": 0}
    TOOL.sent = True
    assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=mine)).json() == {"checked": 1, "changed": 1}
    piece = (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()
    assert (piece["status"], piece["posted_url"], piece["events"][-1]["kind"]) == ("posted", None, "posted")


async def test_not_connected_is_a_failed_row_and_never_stops_the_approval(api, db_session, monkeypatch):
    monkeypatch.setitem(ADAPTERS, SLOT, _adapter("staged"))
    await _on(api, db_session, {})
    pid, mine, _ = await _approved(api, db_session)
    view = (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=mine)).json()
    assert (view["state"], view["note"]) == ("failed", "This tool's connection is missing: page.")
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"


async def test_the_hourly_check_does_nothing_while_every_slot_is_off(db_session):
    assert (await flow.check_all(db_session)) == {"checked": 0, "changed": 0}
    with pytest.raises(NotConnected):
        await flow.check_all(db_session, strict=True)


def test_nothing_leaves_live_and_nothing_skips_a_person():
    assert rules.EDGES["live"] == set() and "live" not in rules.EDGES["none"] and "live" not in rules.EDGES["failed"]


async def test_other_workspaces_are_refused(api, db_session):
    for role in ("ae", "sdr", "partnerships"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}):
            assert (await api.get("/api/v2/content-pieces/publish-slots", headers=headers)).status_code == 403
            assert (await api.post("/api/v2/content-pieces/tool-publish-refresh", headers=headers)).status_code == 403
