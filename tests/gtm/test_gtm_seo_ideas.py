"""Technical SEO feeds content (A): Search Console rows, the website checks and the AI answers audit become separate Suggested backlog items, once each, never Accepted, no agent."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_backlog import inputs, seo_ideas
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from tests.gtm.test_gtm_marketing_backlog import make_channel, marketer

NOW = datetime(2026, 11, 23, 4, 40)


def _row(url, impressions=500, position=8.0, change=-20.0):
    return {"url": url, "title": "x", "clicks": 10, "impressions": impressions, "ctr": 0.02, "position": position, "clicks_prev": 12, "impressions_prev": 400, "change_pct": change}


async def _setup(db_session, monkeypatch, rows):
    owner, _ = await marketer(db_session)
    pillar = await make_channel(db_session, owner=owner, name="Pillar pages (5)")
    blog = await make_channel(db_session, owner=owner, name="Blog articles")
    for key, title, kind, url in (("a1", "ERP implementation guide", "pillar", "https://beacon.li/guide"), ("a2", "Cut rollout time", "blog", "https://beacon.li/blog/rollout"), ("a3", "Beacon vs X", "comparison", "https://beacon.li/vs-x"), ("a4", "Careers", "page", "https://beacon.li/careers")):
        db_session.add(AssetRecord(asset_key=key, title=title, kind=kind, url=url, status="posted"))

    async def fake(session):
        return rows

    monkeypatch.setattr(inputs, "search_rows", fake)
    await db_session.commit()
    return pillar, blog


async def _items(db_session):
    return list(await db_session.scalars(select(Item).order_by(Item.title)))


async def test_a_page_close_to_page_one_with_enough_impressions_gets_one_refresh_idea_in_its_channel(db_session, monkeypatch):
    pillar, blog = await _setup(db_session, monkeypatch, [_row("https://beacon.li/guide"), _row("https://www.beacon.li/blog/rollout/?utm=x", position=3.0), _row("https://beacon.li/vs-x", impressions=50), _row("https://beacon.li/careers"), _row("https://beacon.li/unknown")])
    made = await seo_ideas.run(db_session, NOW)
    await db_session.commit()
    assert made == {"refresh": 1, "fix": 0, "aeo": 0}  # position 3 is already top, 50 impressions is too few, a careers page has no content channel, an unknown page is not ours
    (item,) = await _items(db_session)
    assert item.title == "ERP implementation guide (refresh)" and item.channel_id == pillar.id and item.status == "suggested" and item.source == "agent" and item.accepted_at is None
    assert "500 impressions" in item.why_now and "position of 8.0" in item.why_now and item.evidence[0]["ref"] == "https://beacon.li/guide" and item.suggested_format == "refresh"
    again = await seo_ideas.run(db_session, NOW)
    assert again == {"refresh": 0, "fix": 0, "aeo": 0} and len(await _items(db_session)) == 1  # not repeated


async def test_a_rejected_idea_is_not_suggested_again(db_session, monkeypatch):
    await _setup(db_session, monkeypatch, [_row("https://beacon.li/guide")])
    await seo_ideas.run(db_session, NOW)
    (item,) = await _items(db_session)
    item.status, item.reject_reason = "rejected", "not now"
    await db_session.commit()
    assert await seo_ideas.run(db_session, NOW) == {"refresh": 0, "fix": 0, "aeo": 0}


async def _audit(db_session, key):
    audit = AuditRecord(key=key, name=key, kind="studio")
    db_session.add(audit)
    await db_session.flush()
    return audit


async def test_open_website_findings_make_one_fix_idea_per_content_page_and_ai_answer_gaps_make_pillar_ideas(db_session, monkeypatch):
    pillar, blog = await _setup(db_session, monkeypatch, [])
    sanity, aeo = await _audit(db_session, "website_sanity"), await _audit(db_session, "ai_answers")
    for n, (title, ref, status) in enumerate((("Missing meta description", "beacon.li/blog/rollout", "open"), ("Broken link", "https://beacon.li/blog/rollout/", "open"), ("Old claim", "beacon.li/blog/rollout", "fixed"), ("Slow", "beacon.li/careers", "open"), ("Thin", "beacon.li/vs-x", "open"))):
        db_session.add(FindingRecord(audit_id=sanity.id, fingerprint=f"f{n}", title=title, asset_ref=ref, status=status))
    db_session.add(FindingRecord(audit_id=aeo.id, fingerprint="g1", title="Best CPQ tools for manufacturers", status="open"))
    await db_session.commit()
    made = await seo_ideas.run(db_session, NOW)
    await db_session.commit()
    assert made == {"refresh": 0, "fix": 1, "aeo": 1}  # the comparison page has no comparison channel here, the careers page is not content, a fixed finding does not count
    items = {i.title: i for i in await _items(db_session)}
    fix = items["Fix: Cut rollout time"]
    assert fix.channel_id == blog.id and "2 open findings" in fix.why_now and {e["excerpt"] for e in fix.evidence} == {"Missing meta description", "Broken link"}
    gap = items["Win this AI answer: Best CPQ tools for manufacturers"]
    assert gap.channel_id == pillar.id and gap.status == "suggested"


async def test_a_pass_makes_at_most_ten_ideas_and_nothing_without_channels(db_session, monkeypatch):
    rows = []
    for n in range(14):
        db_session.add(AssetRecord(asset_key=f"p{n}", title=f"Page {n}", kind="pillar", url=f"https://beacon.li/p{n}", status="posted"))
        rows.append(_row(f"https://beacon.li/p{n}"))

    async def fake(session):
        return rows

    monkeypatch.setattr(inputs, "search_rows", fake)
    await db_session.commit()
    assert await seo_ideas.run(db_session, NOW) == {"refresh": 0, "fix": 0, "aeo": 0}  # no plan channels
    owner, _ = await marketer(db_session)
    await make_channel(db_session, owner=owner, name="Pillar pages (5)")
    await db_session.commit()
    assert sum((await seo_ideas.run(db_session, NOW)).values()) == seo_ideas.CAP
