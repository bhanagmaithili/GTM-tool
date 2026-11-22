"""A Website fix made from a finding (Add to Plan): its draft is never empty, and asking again never makes a second one (an open one, or one a person marked posted; a fix the audit itself closed does not count)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select, text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_plan.audit_models import FindingRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_organic_reads import MARKETING, URL
from tests.gtm.test_gtm_marketing_organic_realshape import SITE_ANSWER, _apply
from tests.gtm.test_gtm_marketing_organic_writes import _world


async def _person(session, name, role="marketing"):
    user = await make_user(session, role=role, name=name)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _prod_shape(session, *, owner="harika"):
    """Production's shape: template approver [Raghav], channel owner Harika, the audit's fix owner Vinay (the task of each finding goes to him), the channel on the new flow."""
    raghav, raghav_h = await _person(session, "Raghav")
    harika, harika_h = await _person(session, "Harika")
    vinay, vinay_h = await _person(session, "Vinay")
    _, seo, _, site = await _world(session)
    seo.new_flow, seo.owner_user_id = True, {"harika": harika, "raghav": raghav}[owner]
    seo.setup = {"template": {"owner_id": str(seo.owner_user_id), "approver_ids": [str(raghav)]}}
    site.owner_user_id = vinay
    rows = await _apply(session, site, vinay, SITE_ANSWER)
    meta = next(r for r in rows if r.title.startswith("Meta"))
    return {"raghav": (raghav, raghav_h), "harika": (harika, harika_h), "vinay": (vinay, vinay_h)}, meta, site


async def test_a_finding_with_no_detail_still_gets_a_draft_and_one_with_detail_keeps_its_own_words(api, db_session):
    who, finding, _ = await _prod_shape(db_session)
    other = next(f for f in (await db_session.scalars(select(FindingRecord))).all() if f.id != finding.id)
    finding.detail = None
    await db_session.flush()
    plain = await db_session.get(Piece, uuid.UUID((await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=who["vinay"][1])).json()["piece_id"]))
    assert plain.body.startswith("Website fix: Meta description is missing") and "Page: https://beacon.li/blog/ai-agents-in-implementation" in plain.body
    assert "What is wrong: Meta description is missing" in plain.body and "How to fix it:" in plain.body
    own = await db_session.get(Piece, uuid.UUID((await api.post(f"{URL}/findings/{other.id}/add-to-plan", headers=who["vinay"][1])).json()["piece_id"]))
    assert own.body == other.detail


async def test_asking_again_after_a_person_marked_the_website_fix_posted_returns_it_and_makes_no_second(api, db_session):
    who, finding, _ = await _prod_shape(db_session)
    first = (await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=who["vinay"][1])).json()
    piece = await db_session.get(Piece, uuid.UUID(first["piece_id"]))
    piece.status = "posted"  # a person marked it posted (the finding is still open): the piece leaves the open list
    await db_session.flush()
    again = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=who["vinay"][1])
    assert again.status_code == 200 and again.json()["piece_id"] == first["piece_id"] and again.json()["already"] is True and again.json()["piece_url"] == first["piece_url"]
    assert await db_session.scalar(select(func.count()).select_from(Piece).where(Piece.finding_id == finding.id)) == 1
    row = next(f for f in (await api.get(f"{URL}/site-audit", headers=who["vinay"][1])).json()["findings"] if f["id"] == str(finding.id))
    assert row["piece_id"] == first["piece_id"]


async def test_the_approver_comes_from_the_technical_seo_channel_not_the_channel_the_finding_names(api, db_session):
    """Findings say 'Blog articles' (Data's read). The Blog channel has its own approver; the Website fix is approved by the audit's own channel's approver (Raghav), and the author is whoever pressed."""
    from gtm.modules.marketing_plan.models import ChannelRecord

    who, finding, _ = await _prod_shape(db_session)
    seo = await db_session.scalar(select(ChannelRecord).where(ChannelRecord.name.like("Technical SEO%")))
    blog = await db_session.scalar(select(ChannelRecord).where(ChannelRecord.name.like("Blog articles%")))
    pat, _ = await _person(db_session, "Pat")
    seo.setup, seo.approver_user_id, blog.approver_user_id = {}, who["raghav"][0], pat  # no template approver: the channel's own approver (People) approves
    finding.channel = "Blog articles"
    await db_session.flush()
    made = (await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=who["vinay"][1])).json()
    piece = await db_session.get(Piece, uuid.UUID(made["piece_id"]))
    assert piece.approver_id == who["raghav"][0] != pat and piece.author_id == who["vinay"][0] and piece.channel == "Blog articles"  # filing is as the finding says
    other = next(f for f in (await db_session.scalars(select(FindingRecord))).all() if f.id != finding.id)
    again = (await api.post(f"{URL}/findings/{other.id}/add-to-plan", headers=who["raghav"][1])).json()  # the approver presses: someone else authors it
    second = await db_session.get(Piece, uuid.UUID(again["piece_id"]))
    assert second.approver_id == who["raghav"][0] and second.author_id == who["harika"][0]  # the channel owner


async def test_with_nobody_to_approve_the_page_says_so_in_one_sentence_and_makes_no_piece(api, db_session):
    from gtm.modules.marketing_plan.models import ChannelRecord

    who, finding, _ = await _prod_shape(db_session)
    seo = await db_session.scalar(select(ChannelRecord).where(ChannelRecord.name.like("Technical SEO%")))
    seo.setup, seo.approver_user_id, seo.approver_role = {}, None, None
    await db_session.flush()
    refused = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=who["vinay"][1])
    assert refused.status_code == 409 and refused.json()["detail"] == "Not added: nobody is set to approve Website fixes. Raghav sets the approver in the Technical SEO channel setup."
    assert await db_session.scalar(select(func.count()).select_from(Piece).where(Piece.finding_id == finding.id)) == 0
