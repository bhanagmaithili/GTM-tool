"""A4-3, the Website fix: made from an audit finding (one open piece per finding), closed with a note when the finding goes away, a default chain of the SEO reviewer then the head, and
nothing that sends or publishes. Where the audits are absent every call does nothing."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.content import site_fix, suggested
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import measure_tasks
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"
FROM = f"{PIECES}/from-finding"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _standing_approver(session):
    """The Website fix needs somebody to approve it: the standing approver of the kind (Content approvals settings)."""
    from gtm.modules.content.posting import APPROVERS_KEY
    from gtm.modules.sourcing.settings import load

    row = await load(session)
    row.event_sweeps = {**(row.event_sweeps or {}), APPROVERS_KEY: {"site_fix": str(await make_user(session, role="marketing_head"))}}


async def _finding(session, fingerprint="f1", status="open", url="https://beacon.li/pricing", title="Broken pricing link"):
    audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == "site_sanity")) or AuditRecord(key="site_sanity", name="Site sanity", channel="Blog articles")
    session.add(audit)
    await session.flush()
    await _standing_approver(session)
    row = FindingRecord(audit_id=audit.id, fingerprint=fingerprint, title=title, detail="The link returns a 404.", channel="Blog articles", severity="high", status=status, asset_ref=url)
    session.add(row)
    await session.commit()
    return row


async def test_asking_twice_for_one_open_finding_makes_one_piece(api, db_session):
    _, mine = await _marketer(db_session)
    finding = await _finding(db_session)
    first = await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})
    assert first.status_code == 201, first.text
    again = await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    piece = first.json()
    assert piece["kind"] == "site_fix" and piece["status"] == "draft" and piece["title"] == "Broken pricing link" and piece["link"] == "https://beacon.li/pricing"
    assert piece["finding"] == {"id": str(finding.id), "title": "Broken pricing link", "detail": "The link returns a 404.", "url": "https://beacon.li/pricing", "status": "open", "severity": "high", "resolved_by_audit": False}
    assert (await db_session.scalar(text("select count(*) from content_pieces where kind = 'site_fix'"))) == 1  # a draft: nothing was sent, posted or published


async def test_a_closed_or_unknown_finding_makes_nothing(api, db_session):
    _, mine = await _marketer(db_session)
    fixed = await _finding(db_session, "gone", status="fixed")
    assert (await api.post(FROM, headers=mine, json={"finding_id": str(fixed.id)})).status_code == 409
    assert (await api.post(FROM, headers=mine, json={"finding_id": "00000000-0000-0000-0000-000000000000"})).status_code == 404
    assert (await db_session.scalar(text("select count(*) from content_pieces"))) == 0


async def test_when_the_finding_is_closed_the_piece_is_closed_with_a_note_and_kept(api, db_session):
    _, mine = await _marketer(db_session)
    finding = await _finding(db_session)
    made = (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).json()
    assert await site_fix.on_finding_closed(db_session, finding.id, "fixed") == 1
    await db_session.commit()
    piece = (await api.get(f"{PIECES}/{made['id']}", headers=mine)).json()
    assert piece["status"] == "posted" and piece["posted_url"] is None and piece["finding"]["resolved_by_audit"] is True
    note = [e for e in piece["events"] if e["kind"] == "resolved_by_audit"]
    assert len(note) == 1 and "not published or sent" in note[0]["body"]
    assert await site_fix.on_finding_closed(db_session, finding.id, "fixed") == 0  # nothing left to close: no second note
    assert (await db_session.scalar(select(Piece.id).where(Piece.id == made["id"]))) is not None  # never deleted
    assert "site_fix" not in measure_tasks.DEFAULT_DAYS  # closing is not a post that earns a Measure task


async def test_a_finding_that_comes_back_makes_a_new_piece_after_the_old_one_was_closed(api, db_session):
    _, mine = await _marketer(db_session)
    finding = await _finding(db_session)
    first = (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).json()
    await site_fix.on_finding_closed(db_session, finding.id, "dismissed")
    await db_session.commit()
    finding.status = "open"
    await db_session.commit()
    second = (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).json()
    assert second["id"] != first["id"] and second["status"] == "draft"


async def test_the_sweep_closes_only_the_fixes_whose_finding_is_no_longer_open(db_session):
    still, gone, dismissed = await _finding(db_session, "a"), await _finding(db_session, "b", title="Typo"), await _finding(db_session, "c", title="Old banner")
    for row in (still, gone, dismissed):
        assert await site_fix.create_from_finding(db_session, row.id) is not None
    gone.status, dismissed.status = "fixed", "dismissed"
    await db_session.commit()
    assert await site_fix.sweep_closed(db_session) == 2
    await db_session.commit()
    states = {p.title: p.status for p in (await db_session.scalars(select(Piece).where(Piece.kind == "site_fix"))).all()}
    assert states == {"Broken pricing link": "draft", "Typo": "posted", "Old banner": "posted"}
    notes = [e.body for e in (await db_session.scalars(select(Event).where(Event.kind == "resolved_by_audit"))).all()]
    assert sorted(("dismissed" in n) for n in notes) == [False, True]
    assert await site_fix.sweep_closed(db_session) == 0  # idempotent


async def test_where_the_audits_are_absent_every_call_does_nothing(api, db_session, monkeypatch):
    _, mine = await _marketer(db_session)
    finding = await _finding(db_session)
    made = (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).json()
    monkeypatch.setattr(site_fix, "_models", lambda: None)
    assert await site_fix.create_from_finding(db_session, finding.id) is None
    assert await site_fix.sweep_closed(db_session) == 0
    piece = (await api.get(f"{PIECES}/{made['id']}", headers=mine)).json()
    assert piece["status"] == "draft" and piece["finding"]["status"] == "unknown"  # shown, not an error
    assert (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).status_code == 404


async def test_a_piece_that_is_not_a_website_fix_has_no_finding(api, db_session):
    _, mine = await _marketer(db_session)
    made = (await api.post(PIECES, headers=mine, json={"title": "A post", "kind": "post", "body": "x"})).json()
    assert made["finding"] is None


async def test_the_default_chain_for_a_website_fix_is_the_seo_reviewer_then_the_head(api, db_session):
    assert [(label, who) for label, who, _, _ in suggested.TEMPLATES["site_fix"]] == [("SEO check", "seo"), ("Head approval", "head")]  # seats an admin fills: no name in the code
    admin = await make_user(db_session, role="admin")
    seo, _ = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    h = {**bearer(token_for(admin, "admin")), **MARKETING}
    plan = (await api.post(f"{SETTINGS}/suggested-chains/preview", headers=h, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})).json()
    fix = {k["kind"]: k for k in plan["kinds"]}["site_fix"]
    assert fix["state"] == "create" and [s["who"] for s in fix["steps"]] == ["the SEO reviewer", "the head of marketing"]


async def test_ae_sdr_partnerships_and_viewer_get_403(api, db_session):
    finding = await _finding(db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.post(FROM, headers=headers, json={"finding_id": str(finding.id)})).status_code == 403
    assert (await db_session.scalar(text("select count(*) from content_pieces"))) == 0


async def _run(session, audit_id):
    from gtm.modules.marketing_plan.audit_models import AuditRunRecord
    from gtm.platform.types import utc_now_naive

    run = AuditRunRecord(audit_id=audit_id, status="succeeded", started_at=utc_now_naive())
    session.add(run)
    await session.flush()
    return run


async def test_a_finding_a_later_audit_no_longer_shows_closes_its_website_fix_at_once(api, db_session):
    from gtm.modules.marketing_plan import findings

    _, mine = await _marketer(db_session)
    finding = await _finding(db_session)
    made = (await api.post(FROM, headers=mine, json={"finding_id": str(finding.id)})).json()
    audit = await db_session.get(AuditRecord, finding.audit_id)
    await findings.apply(db_session, audit, await _run(db_session, audit.id), {"findings": []}, complete=True)
    await db_session.commit()
    piece = (await api.get(f"{PIECES}/{made['id']}", headers=mine)).json()
    assert (await db_session.get(FindingRecord, finding.id)).status == "fixed"
    assert piece["status"] == "posted" and piece["finding"]["resolved_by_audit"] is True and piece["posted_url"] is None
    assert len([e for e in piece["events"] if e["kind"] == "resolved_by_audit"]) == 1


async def test_dismissing_a_finding_closes_its_website_fix_and_a_failure_never_stops_the_dismissal(api, db_session, monkeypatch):
    from gtm.modules.marketing_plan import findings

    user, mine = await _marketer(db_session)
    first, second = await _finding(db_session, "f1"), await _finding(db_session, "f2", url="https://beacon.li/about", title="Typo on the about page")
    made = (await api.post(FROM, headers=mine, json={"finding_id": str(first.id)})).json()
    await findings.dismiss(db_session, first, user)
    await db_session.commit()
    assert (await api.get(f"{PIECES}/{made['id']}", headers=mine)).json()["status"] == "posted"

    async def broken(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(site_fix, "on_finding_closed", broken)
    await findings.dismiss(db_session, second, user)
    await db_session.commit()
    assert (await db_session.get(FindingRecord, second.id)).status == "dismissed"  # the finding still closed
