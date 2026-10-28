"""Team knowledge: the documents Zippy works from, searched in Postgres and summarised only on request.

Claude runs against recorded responses and Google against a stand-in; nothing here calls either for real.
"""
from __future__ import annotations

import base64
from types import SimpleNamespace

from sqlalchemy import text

from app.clients.google_drive import KnowledgeFile
from app.services import knowledge_sources as legacy_fetch
from gtm.modules.knowledge import service
from gtm.modules.knowledge.text import google_file, passages
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_assistant import _stream, _thread, claude  # noqa: F401  (claude is a fixture)

SOP = ("Qualified meetings\n\nA meeting counts as qualified only when someone at VP level or above attends, the economic buyer is known, "
       "there is real pain and a plan to act within 6-8 months, and ROI is visible from their numbers.")  # fmt: skip
AE_ONLY = "Discovery for AEs\n\nOpen every discovery call by confirming the implementation backlog and the go-live dates they have promised."


async def _people(db_session):
    admin = await make_user(db_session, role="admin")
    sdr = await make_user(db_session, role="sdr")
    ae = await make_user(db_session, role="ae")
    return token_for(admin, "admin"), token_for(sdr, "sdr"), token_for(ae, "ae")


async def _add(api, token, **body):
    payload = {"kind": "sop", "audience": ["everyone"], "mode": "lookup", "origin": "text", **body}
    return await api.post("/api/v2/knowledge/sources", json=payload, headers=bearer(token))


def test_passages_keep_the_heading_they_sit_under():
    doc = "Start here\n\n" + "Every account belongs to one motion. " * 40 + "\n\nWho to contact\n\nDirectors make good entry points."
    found = passages(doc)
    assert [p.heading for p in found] == ["Start here", "Who to contact"]
    assert all(len(p.body) <= 2000 for p in found) and found[1].body == "Directors make good entry points."


def test_google_links_are_recognised_and_other_links_are_not():
    assert google_file("https://docs.google.com/document/d/1ArVvb2UGcaB5K71fZ-BSGzEA/edit?tab=t.0") == "1ArVvb2UGcaB5K71fZ-BSGzEA"
    assert google_file("https://drive.google.com/open?id=1xHMHPNtAzscZGVw") == "1xHMHPNtAzscZGVw"
    assert google_file("https://example.com/document/d/123456789012") is None


async def test_editors_add_sources_and_each_role_searches_only_its_own(api, db_session):
    admin, sdr, ae = await _people(db_session)
    assert (await _add(api, sdr, title="Mine", text=SOP)).status_code == 403
    assert (await _add(api, admin, title="Sales SOP", text=SOP)).status_code == 201
    ae_only = await _add(api, admin, title="AE discovery", text=AE_ONLY, audience=["ae"])
    assert ae_only.status_code == 201

    # The page shows each person the sources their Zippy reads, and no others.
    listing = (await api.get("/api/v2/knowledge/sources", headers=bearer(sdr))).json()
    assert {s["title"] for s in listing["items"]} == {"Sales SOP"} and listing["can_edit"] is False
    assert (await api.get(f"/api/v2/knowledge/sources/{ae_only.json()['id']}", headers=bearer(sdr))).status_code == 404
    assert (await api.get(f"/api/v2/knowledge/sources/{ae_only.json()['id']}", headers=bearer(ae))).status_code == 200
    assert {s["title"] for s in (await api.get("/api/v2/knowledge/sources", headers=bearer(admin))).json()["items"]} == {"Sales SOP", "AE discovery"}

    async def titles(token, q):
        return [hit["title"] for hit in (await api.get("/api/v2/knowledge/search", params={"q": q}, headers=bearer(token))).json()]

    assert await titles(sdr, "what makes a meeting qualified") == ["Sales SOP"]
    assert await titles(sdr, "implementation backlog discovery") == []
    assert await titles(ae, "implementation backlog discovery") == ["AE discovery"]


async def test_short_sources_are_their_own_brief_and_long_ones_wait_for_a_summary(api, db_session):
    admin, _, _ = await _people(db_session)
    short = (await _add(api, admin, title="Sales SOP", text=SOP, mode="always")).json()
    long = (await _add(api, admin, title="BDR manual", text=SOP + "\n\n" + "Call every Tier A account within 24 hours. " * 200, mode="always")).json()
    assert (short["has_brief"], short["brief_by"]) == (True, "text") and long["has_brief"] is False

    cost = (await api.get(f"/api/v2/knowledge/sources/{long['id']}/summary-cost", headers=bearer(admin))).json()
    assert cost["usd"] > 0 and cost["input_tokens"] > 2000 and cost["model"]
    written = (await api.put(f"/api/v2/knowledge/sources/{long['id']}/brief", json={"brief": "Tier A within 24 hours."}, headers=bearer(admin))).json()
    assert (written["brief_by"], written["brief_stale"]) == ("person", False)

    changed = (await api.patch(f"/api/v2/knowledge/sources/{long['id']}", json={"text": SOP + " Always log the call within 15 minutes. " * 200},
                               headers=bearer(admin))).json()  # fmt: skip
    assert changed["brief_stale"] is True and changed["brief_by"] == "person"


async def test_zippy_keeps_the_brief_in_mind_and_searches_the_rest(api, db_session, claude):  # noqa: F811
    admin, sdr, _ = await _people(db_session)
    await _add(api, admin, title="Sales SOP", text=SOP, mode="always")
    await _add(api, admin, title="AE discovery", text=AE_ONLY, audience=["ae"], mode="always")
    thread = await _thread(api, sdr)
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "search_knowledge", "input": {"query": "qualified meeting VP"}}, stop="tool_use"),
        _stream({"type": "text", "text": "A VP or above has to attend (per the Sales SOP)."}),
    ]

    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "What counts as qualified?"}, headers=bearer(sdr))

    system = " ".join(block["text"] for block in claude.requests[0]["body"]["system"])
    assert "## Sales SOP" in system and "economic buyer is known" in system and "AE discovery" not in system
    result = claude.requests[1]["body"]["messages"][-1]["content"][0]["content"]
    assert "Sales SOP" in result and "VP level or above" in result


async def test_zippy_debriefs_a_recorded_call_from_its_whole_transcript(api, db_session, claude):  # noqa: F811
    _, sdr, _ = await _people(db_session)
    prospect = await make_prospect(db_session, await make_account(db_session), first_name="Priya", last_name="Rao")
    transcript = "Rep: How long is your implementation cycle?\n" * 40 + "Priya: We want this live before Q3, and our VP signs off."
    recording = await insert_row(db_session, "call_recordings", contact_id=prospect, status="ready", transcript=transcript, audio_duration_seconds=420)
    thread = await _thread(api, sdr, {"type": "call", "id": str(recording), "label": "Call with Priya Rao"})
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "get_call", "input": {"call_id": str(recording)}}, stop="tool_use"),
        _stream({"type": "text", "text": "Pain and timeline are there; the VP wasn't on the call."}),
    ]

    await api.post(f"/api/v2/assistant/threads/{thread}/messages", headers=bearer(sdr),
                   json={"playbook": "call_debrief", "context": {"type": "call", "id": str(recording), "label": "Call with Priya Rao"}})  # fmt: skip

    note = claude.requests[0]["body"]["messages"][1]["content"]
    assert f"call id {recording}" in note and "qualification check" in note
    result = claude.requests[1]["body"]["messages"][-1]["content"][0]["content"]
    assert "live before Q3" in result and "Priya Rao" in result and len(result) > 1500


async def test_a_summary_is_a_paid_call_made_only_when_asked(api, db_session, claude):  # noqa: F811
    admin, _, _ = await _people(db_session)
    long = (await _add(api, admin, title="BDR manual", text="Call every Tier A account within 24 hours. " * 300, mode="always")).json()
    claude.script = [_stream({"type": "text", "text": "Tier A accounts: start the cadence within 24 hours."})]

    done = (await api.post(f"/api/v2/knowledge/sources/{long['id']}/summary", headers=bearer(admin))).json()

    assert (done["brief_by"], done["has_brief"], done["brief_stale"]) == ("claude", True, False) and len(claude.requests) == 1
    logged = (await db_session.execute(text("SELECT feature, cost_usd FROM ai_calls WHERE feature = 'zippy.knowledge'"))).all()
    assert len(logged) == 1 and logged[0].cost_usd > 0


def _pdf(line: str) -> bytes:
    stream = f"BT /F1 18 Tf 72 720 Td ({line}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]  # fmt: skip
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)


async def test_a_pdf_is_read_on_upload(api, db_session):
    admin, _, _ = await _people(db_session)
    body = {"title": "Battlecard", "kind": "competitors", "audience": ["everyone"], "file_name": "rocketlane.pdf",
            "data": base64.b64encode(_pdf("Keep Rocketlane as your PSA and run both on one live project")).decode()}  # fmt: skip

    made = await api.post("/api/v2/knowledge/sources/pdf", json=body, headers=bearer(admin))

    assert made.status_code == 201 and made.json()["words"] > 5 and made.json()["origin"] == "pdf"
    hits = (await api.get("/api/v2/knowledge/search", params={"q": "Rocketlane PSA"}, headers=bearer(admin))).json()
    assert hits and hits[0]["title"] == "Battlecard"


async def test_the_legacy_app_fetches_google_files_and_says_why_when_it_cannot(api, db_session, monkeypatch):
    from app.models.user_email_connection import UserEmailConnection

    admin_id = await make_user(db_session, role="admin", email="annie@beacon.test")
    admin = token_for(admin_id, "admin")
    made = (await _add(api, admin, title="Comp plan", origin="google", url="https://docs.google.com/document/d/1ArVvb2UGcaB5K71fZ/edit")).json()
    assert made["status"] == "pending"
    source = (await service.google_sources(db_session))[0]

    assert await legacy_fetch.fetch_source(db_session, source, user_id=admin_id) == "error"
    assert "Connect your Google account" in (await api.get(f"/api/v2/knowledge/sources/{made['id']}", headers=bearer(admin))).json()["error"]

    db_session.add(UserEmailConnection(user_id=admin_id, email_address="annie@beacon.test",
                                       token_data={"token": "t", "scopes": ["https://www.googleapis.com/auth/drive.readonly"]}))  # fmt: skip
    await db_session.flush()
    answers = [dict(status=0, name="Comp plan", modified_time="2026-10-27T10:15:30.123Z", mime_type="text/markdown",
                    data=b"# Points\n\nA qualified M1 meeting earns 2 points; M2 and M4 earn 1."), dict(status=403)]  # fmt: skip

    async def fake_fetch(**kwargs):
        # An unexpired token comes back as it went in, as the real helper does.
        return KnowledgeFile(updated_token=kwargs["token_data"], **answers.pop(0))

    monkeypatch.setattr(legacy_fetch, "fetch_knowledge_file", fake_fetch)
    assert await legacy_fetch.fetch_source(db_session, source, user_id=admin_id) == "fetched"
    fetched = (await api.get(f"/api/v2/knowledge/sources/{made['id']}", headers=bearer(admin))).json()
    assert fetched["status"] == "ready" and "M1 meeting earns 2 points" in fetched["preview"] and fetched["remote_modified_at"]

    assert await legacy_fetch.fetch_source(db_session, source, user_id=admin_id) == "error"
    failed = (await api.get(f"/api/v2/knowledge/sources/{made['id']}", headers=bearer(admin))).json()
    assert "annie@beacon.test can't open this file" in failed["error"] and "M1 meeting" in failed["preview"]
    hits = (await api.get("/api/v2/knowledge/search", params={"q": "M1 points"}, headers=bearer(admin))).json()
    assert hits and hits[0]["title"] == "Comp plan"


def test_whose_material_each_role_reads():
    def actor(role, caps=()):
        return SimpleNamespace(role=role, can=lambda c: role in ("admin", "superadmin") or c in caps)

    assert service.audiences(actor("sdr")) == {"everyone", "sdr"} and service.audiences(actor("agency")) == {"everyone", "sdr"}
    assert service.audiences(actor("ae")) == {"everyone", "ae"} and service.audiences(actor("marketing")) == {"everyone"}
    # Leadership reads it all: whoever keeps the knowledge or sees every scorecard.
    assert service.audiences(actor("ae", ("manage_knowledge",))) == {"everyone", "sdr", "ae", "leadership"}
    assert service.audiences(actor("marketing", ("view_team_scorecards",))) == {"everyone", "sdr", "ae", "leadership"}
