"""Technical SEO as research (B): the page's Search Console numbers, its open website checks and the AI answers gaps on its topic are added to a piece's research; the author can turn that off per piece; nothing is sent."""
from __future__ import annotations

from uuid import UUID
from types import SimpleNamespace

from gtm.modules.content_sequences import research_inputs, seo_evidence
from gtm.modules.marketing_backlog import inputs, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from tests.gtm.test_gtm_content_research_inputs import PIECES, _waiting_run
from tests.gtm.test_gtm_marketing_backlog import make_channel

PAGE = "https://beacon.li/blog/rollout"
ROW = {"url": PAGE, "title": "Cut rollout time", "clicks": 12, "impressions": 640, "ctr": 0.02, "position": 9.4, "clicks_prev": 20, "impressions_prev": 600, "change_pct": -40.0}


async def _audit(db_session, key):
    audit = AuditRecord(key=key, name=key, kind="studio")
    db_session.add(audit)
    await db_session.flush()
    return audit


async def _findings(db_session):
    sanity, aeo = await _audit(db_session, "website_sanity"), await _audit(db_session, "ai_answers")
    db_session.add_all([FindingRecord(audit_id=sanity.id, fingerprint="f1", title="Missing meta description", asset_ref="beacon.li/blog/rollout", status="open"), FindingRecord(audit_id=sanity.id, fingerprint="f2", title="Old claim", asset_ref="beacon.li/blog/rollout", status="fixed"),
                        FindingRecord(audit_id=sanity.id, fingerprint="f3", title="Other page", asset_ref="beacon.li/other", status="open"),
                        FindingRecord(audit_id=aeo.id, fingerprint="g1", title="Fastest ERP rollout time for mid-size firms", status="open"), FindingRecord(audit_id=aeo.id, fingerprint="g2", title="Best CPQ tools", status="open")])
    await db_session.commit()


async def test_the_evidence_names_the_pages_numbers_its_open_checks_and_the_topics_ai_gaps(db_session, monkeypatch):
    async def rows(session):
        return [ROW]

    monkeypatch.setattr(inputs, "search_rows", rows)
    await _findings(db_session)
    idea = SimpleNamespace(title="Cut rollout time (refresh)", evidence=[{"source": "Search Console", "ref": PAGE, "excerpt": "x"}, {"source": "n", "ref": "", "excerpt": "y"}])
    got = await seo_evidence.items(db_session, SimpleNamespace(title="ERP rollout time for mid-size firms"), idea)
    by = {i["title"]: i for i in got}
    perf = by["Search performance: Cut rollout time"]
    assert "640 impressions" in perf["summary"] and "average position 9.4" in perf["summary"] and "-40%" in perf["summary"] and perf["url"] == PAGE and perf["source"] == "search evidence"
    assert "- Missing meta description" in by[f"Open website checks on {PAGE}"]["summary"] and "Old claim" not in by[f"Open website checks on {PAGE}"]["summary"] and "Other page" not in by[f"Open website checks on {PAGE}"]["summary"]
    assert "Fastest ERP rollout time" in by["AI answers that do not name Beacon on this topic"]["summary"] and "CPQ" not in by["AI answers that do not name Beacon on this topic"]["summary"]
    assert await seo_evidence.items(db_session, None, None) == []  # nothing to say adds nothing


async def test_the_runs_research_carries_the_evidence_until_the_author_turns_it_off(api, db_session, monkeypatch):
    async def rows(session):
        return [ROW]

    monkeypatch.setattr(inputs, "search_rows", rows)
    await _findings(db_session)
    sid, mine, _, run = await _waiting_run(api, db_session, "article")
    channel = await make_channel(db_session)
    db_session.add(Item(channel_id=channel.id, title="Cut rollout time (refresh)", dedupe_key=service.normalise("Cut rollout time (refresh)"), source="agent", status="scheduled", run_id=run["id"], evidence=[{"source": "Search Console", "ref": PAGE, "excerpt": "x"}]))
    await db_session.commit()
    piece = (await api.get(f"{PIECES}/{run['piece_id']}", headers=mine)).json()
    assert piece["use_search_evidence"] is True
    from gtm.modules.content.models import ContentPieceRecord as Piece

    got = await research_inputs.for_run(db_session, SimpleNamespace(id=UUID(run["id"]), notes=None, references=None), await db_session.get(Piece, UUID(run["piece_id"])), "article")
    assert [i["title"] for i in got["research"] if i["source"] == "search evidence"][0] == "Search performance: Cut rollout time"
    off = await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"use_search_evidence": False})
    assert off.status_code == 200 and off.json()["use_search_evidence"] is False
    got = await research_inputs.for_run(db_session, SimpleNamespace(id=UUID(run["id"]), notes=None, references=None), await db_session.get(Piece, UUID(run["piece_id"])), "article")
    assert not [i for i in got["research"] if i["source"] == "search evidence"]
    on = await api.patch(f"{PIECES}/{run['piece_id']}", headers=mine, json={"use_search_evidence": True})
    assert on.json()["use_search_evidence"] is True
