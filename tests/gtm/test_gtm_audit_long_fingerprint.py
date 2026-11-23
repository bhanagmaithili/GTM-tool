# ruff: noqa: F811
"""A fingerprint longer than 64 characters is kept whole (hashed), so findings whose keys share their first 64 characters stay separate findings; a record filed under the old cut-off key is taken over once."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.marketing_plan import findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from tests.gtm.test_gtm_audit_site_input import _ready
from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _answer, studio  # noqa: F401 - the fixture

PAGE = "/blog/scale-saas-professional-services-without-hiring"
KEYS = [f"unsourced_claim:{PAGE}:{claim}" for claim in ("60%-existing-arr", "40%-faster-go-live", "3x-more-projects", "90%-less-rework", "2-weeks-to-live", "50%-fewer-tickets", "10x-throughput", "70%-lower-cost")]


def _rows(keys=KEYS):
    return [{"title": f"Source the statistic {i}", "detail": "x", "channel": "Technical SEO", "severity": "medium", "fingerprint": k, "asset_ref": f"https://beacon.li{PAGE}"} for i, k in enumerate(keys)]


async def _run(api, db_session, ceo, rows):
    await db_session.execute(text("UPDATE mp_audit_run SET status = 'succeeded'"))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
    await db_session.commit()
    return run


def test_the_keys_share_64_characters_and_the_function_keeps_them_apart():
    assert len({k[:64] for k in KEYS}) == 1 and len(KEYS[0]) > 64  # the real shape: the same first 64 characters
    keys = {findings.fingerprint("site", "c", "t", k) for k in KEYS}
    assert len(keys) == 8 and all(len(k) == 40 for k in keys)
    assert findings.fingerprint("site", "c", "t", "meta:/a") == "meta:/a" and findings.fingerprint("site", "c", "t", "x" * 64) == "x" * 64  # 64 or fewer: as sent


async def test_eight_long_keys_are_eight_findings_and_a_second_run_adds_none(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = await _run(api, db_session, ceo, _rows())
    assert len(list(await db_session.scalars(select(FindingRecord)))) == 8
    stored = await db_session.scalar(text("SELECT new_found FROM mp_audit_run WHERE id = :i"), {"i": run["id"]})
    assert stored == 8  # none dropped silently
    await _run(api, db_session, ceo, _rows())
    assert len(list(await db_session.scalars(select(FindingRecord)))) == 8
    assert await db_session.scalar(text("SELECT sum(new_found) FROM mp_audit_run WHERE started_at = (SELECT max(started_at) FROM mp_audit_run)")) == 0  # the second apply: none new


async def test_a_record_filed_under_the_old_cut_off_key_is_taken_over_once_and_never_duplicated_or_closed(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint=KEYS[0][:64], title="Old record", severity="medium", status="open", asset_ref=findings.norm_ref(f"https://beacon.li{PAGE}")))
    await db_session.commit()
    old_id = await db_session.scalar(select(FindingRecord.id))
    await _run(api, db_session, ceo, _rows())
    rows = list(await db_session.scalars(select(FindingRecord)))
    assert len(rows) == 8 and sum(1 for f in rows if f.id == old_id) == 1
    taken = next(f for f in rows if f.id == old_id)
    assert taken.status == "open" and taken.fingerprint == findings.fingerprint("site", "Technical SEO", "x", KEYS[0])  # re-keyed to the full key's hash; the first matching row took it
    assert all(f.status == "open" for f in rows)  # nothing was closed
    await _run(api, db_session, ceo, _rows())
    assert len(list(await db_session.scalars(select(FindingRecord)))) == 8  # and no second takeover next week
