"""Weekly Tier 1 coverage (G-20): per Tier 1 account the week's touches, replies, meetings and signals, matching what the timeline reader says;
other weeks and non-Tier 1 accounts stay out; Sales reads, nothing writes; the export is a CSV."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import text

from gtm.modules.engagement import store
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

URL = "/api/v2/marketing/abm/coverage"
MON = datetime(2026, 11, 9)


async def _touch(db, contact, kind, at, meta="{}", source="manual"):
    await db.execute(text("INSERT INTO activities (id, type, contact_id, created_at, source, metadata) VALUES (gen_random_uuid(), :t, :c, :at, :s, CAST(:m AS jsonb))"), {"t": kind, "c": contact, "at": at, "s": source, "m": meta})


async def _signal(db, account, at):
    await db.execute(text("INSERT INTO intent_signal (id, company_id, domain, source, polarity, type, signal_key, created_at, captured_at, date, strength) VALUES (gen_random_uuid(), :c, 'x.com', 'marketing', 'positive', 'post_reply', gen_random_uuid()::text, :at, :at, '2026-11-10', 'medium')"), {"c": account, "at": at})


async def test_week_counts_match_the_timeline_and_other_weeks_stay_out(api, db_session):
    mkt = token_for(await make_user(db_session, role="marketing"), "marketing")
    a = await make_account(db_session, name="Acme", domain="acme.com", abm_tier="tier_1")
    b = await make_account(db_session, name="Beta", domain="beta.com", abm_tier="tier_1")
    await make_account(db_session, name="Gamma", domain="gamma.com")  # not Tier 1
    champion = await make_prospect(db_session, a, buying_role="champion", email="c@acme.com")
    other = await make_prospect(db_session, b, persona="user", email="u@beta.com")
    for day in (10, 11, 12):
        await _touch(db_session, champion, "call", datetime(2026, 11, day, 10))
    await _touch(db_session, champion, "linkedin", datetime(2026, 11, 3, 10))  # last week
    await _touch(db_session, other, "linkedin", datetime(2026, 11, 13, 9))
    await _signal(db_session, a, datetime(2026, 11, 11, 8))
    await _signal(db_session, a, datetime(2026, 11, 2, 8))  # last week
    await db_session.commit()

    report = (await api.get(f"{URL}?week=2026-11-12", headers=bearer(mkt))).json()
    assert report["week"] == "2026-11-09" and report["week_end"] == "2026-11-15"
    rows = {r["name"]: r for r in report["rows"]}
    assert set(rows) == {"Acme", "Beta"}
    assert (rows["Acme"]["touches"], rows["Acme"]["signals"], rows["Acme"]["roles_touched"], rows["Acme"]["roles_missing"]) == (3, 1, ["champion"], ["economic_buyer"])
    assert (rows["Beta"]["touches"], rows["Beta"]["signals"]) == (1, 0)
    assert report["touches"] == 4 and report["signals"] == 1 and report["untouched"] == 0

    # The same touches, read from each account's own timeline.
    for account, name in ((a, "Acme"), (b, "Beta")):
        found = await store.account(db_session, account, datetime(2026, 11, 20))
        mine = [e for e in found.events if MON <= e.at < datetime(2026, 11, 16) and e.side == "rep" and e.kind != "meeting"]
        assert len(mine) == rows[name]["touches"]

    quiet = (await api.get(f"{URL}?week=2026-11-23", headers=bearer(mkt))).json()
    assert quiet["untouched"] == 2 and quiet["touches"] == 0


async def test_sales_reads_it_and_the_export_is_csv(api, db_session):
    rep = token_for(await make_user(db_session, role="sales"), "sales")
    await make_account(db_session, name="=Evil", domain="evil.com", abm_tier="tier_1")
    await db_session.commit()
    assert (await api.get(URL, headers=bearer(rep))).status_code == 200
    out = await api.get(f"{URL}/export?week=2026-11-09", headers=bearer(rep))
    assert out.status_code == 200 and out.headers["content-type"].startswith("text/csv")
    assert "account,domain,week_start,touches" in out.text and "'=Evil" in out.text
    assert (await api.post(URL, headers=bearer(rep))).status_code in (404, 405)  # nothing writes
