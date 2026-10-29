"""A rep's own prep notes: pasted in for a call or a meeting, shown with who added them and when, replaced by the next
paste and removable; and Copy context, what our prep would read, written for their own AI without our citation keys."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from gtm.modules.research.models import ResearchBrief
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_user, token_for
from tests.gtm.test_gtm_prep import _world


async def test_pasted_call_notes_sit_beside_our_prep_and_are_not_ai_usage(api, db_session):
    rep, _account, dana, _ = await _world(db_session)
    admin = await make_user(db_session, role="admin")
    token = token_for(rep, "sdr")

    first = await api.put(f"/api/v2/calls/prep/{dana}/notes", json={"text": "  Opener: ask about UAT.  "}, headers=bearer(token))
    assert first.status_code == 200, first.text
    saved = first.json()
    assert (saved["notes"]["text"], saved["notes"]["by"]["name"]) == ("Opener: ask about UAT.", "Sam SDR")
    assert saved["brief"] is None and saved["run"] is None  # notes aren't a prep run
    await api.put(f"/api/v2/calls/prep/{dana}/notes", json={"text": "## From my research\n- Lead with go-live time"}, headers=bearer(token))
    assert (await api.get(f"/api/v2/calls/prep/{dana}", headers=bearer(token))).json()["notes"]["text"].startswith("## From my research")
    assert (await api.put(f"/api/v2/calls/prep/{dana}/notes", json={"text": ""}, headers=bearer(token))).status_code == 422
    assert (await api.put(f"/api/v2/calls/prep/{uuid.uuid4()}/notes", json={"text": "x"}, headers=bearer(token))).status_code == 404

    removed = (await api.delete(f"/api/v2/calls/prep/{dana}/notes", headers=bearer(token))).json()
    assert removed["notes"] is None
    kept = await db_session.scalar(select(func.count()).select_from(ResearchBrief).where(ResearchBrief.kind == "call_notes", ResearchBrief.prospect_id == dana))
    assert kept == 2  # both pastes stay on record, hidden
    usage = (await api.get("/api/v2/assistant/usage", headers=bearer(token_for(admin, "admin")))).json()
    assert usage["runs"] == []  # pasted notes cost nothing and aren't in the AI audit


async def test_copy_context_reads_like_our_prep_without_its_citation_keys(api, db_session):
    rep, account, dana, _ = await _world(db_session)
    token = token_for(rep, "sdr")
    now = utc_now_naive()
    await add_activity(db_session, type="call", contact_id=dana, call_outcome="connected", content="Requirements take six weeks.", created_by_id=rep,
                       created_at=now - timedelta(days=2))  # fmt: skip
    db_session.add(ResearchBrief(
        kind="account", status="ready", account_id=account, finished_at=datetime.now(timezone.utc),
        content={"thesis": [{"text": "Long enterprise implementations.", "cites": [1, 2]}]},
        sources=[{"n": 1, "key": "https://appian.com/careers", "kind": "web", "title": "Careers", "url": "https://appian.com/careers"},
                 {"n": 2, "key": "crm:prospect:abc", "kind": "crm", "title": "Dana"}],
    ))  # fmt: skip
    meeting = await insert_row(db_session, "meetings", title="Delivery demo", company_id=account, scheduled_at=now + timedelta(days=1), manually_linked=False,
                               attendees=[{"name": "Dana Whitfield", "email": "dana@appian.example", "contact_id": str(dana)}])  # fmt: skip
    await db_session.commit()

    call = (await api.get(f"/api/v2/calls/prep/{dana}/context", headers=bearer(token))).json()["text"]
    assert call.startswith("Today is") and "Dana Whitfield" in call and "call number 2" in call
    assert "Long enterprise implementations. [https://appian.com/careers]" in call  # a page they can open; our record keys go
    assert "[crm:" not in call and "keys in brackets" not in call
    demo = (await api.get(f"/api/v2/meetings/{meeting}/prep/context", headers=bearer(token))).json()["text"]
    assert "Delivery demo" in demo and "Dana Whitfield" in demo and "[crm:" not in demo
    assert (await api.get(f"/api/v2/meetings/{uuid.uuid4()}/prep/context", headers=bearer(token))).status_code == 404

    saved = (await api.put(f"/api/v2/meetings/{meeting}/prep/notes", json={"text": "Bring the HighRadius story."}, headers=bearer(token))).json()
    assert saved["notes"]["text"] == "Bring the HighRadius story." and saved["brief"] is None
    assert (await api.delete(f"/api/v2/meetings/{meeting}/prep/notes", headers=bearer(token))).json()["notes"] is None
