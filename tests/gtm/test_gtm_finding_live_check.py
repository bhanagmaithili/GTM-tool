"""'Seen on the page': a finding's quoted text is looked for on the live page (visible text, then the raw HTML); a misquote is not_found and its task says verify first. A fake page only, no network."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.marketing_plan import audits_live_check as live, audits_run, findings, page_text
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from tests.gtm.test_gtm_marketing_audits import _plan
from tests.gtm.test_gtm_marketing_control import _person

HTML = ('<html><head><title>Beacon</title><script>var promo = "Preview placeholder text here";</script></head><body><h1>Go live faster</h1><p>Customers report 60% faster go-lives, 50% lower costs and 90% fewer errors.</p>'
        '<div hidden>Publishing preview placeholder block</div><div style="display: none">Hidden by style: secret offer text</div></body></html>')
PAGE = "beacon.li/pillar/erp"


def _fake(monkeypatch, html=HTML, error=None):
    seen = []

    async def fetch(url, hosts=(), client=None, public=False, raw=False):
        seen.append((url, public, raw))
        if error:
            return {"item_id": url, "url": url, "text": "", "error": error}
        return {"item_id": url, "url": url, "text": page_text.visible_text(html), "html": html, "shown": page_text.visible_text(html, strict=True)} if raw else {"item_id": url, "url": url, "text": page_text.visible_text(html)}

    monkeypatch.setattr(page_text, "fetch", fetch)
    return seen


def _row(title="Unsupported figure", detail=None, excerpt=None, ref=PAGE):
    return {"title": title, "detail": detail, "asset_ref": ref, "meta": None, "raw": {"excerpt": excerpt} if excerpt else {}}


def test_the_visible_text_leaves_out_hidden_elements_but_the_plain_reading_keeps_them():
    assert "placeholder block" not in page_text.visible_text(HTML, strict=True) and "secret offer" not in page_text.visible_text(HTML, strict=True) and "60% faster" in page_text.visible_text(HTML, strict=True)
    assert "placeholder block" in page_text.visible_text(HTML)  # unchanged for every other caller


def test_quotes_come_from_the_excerpt_else_the_quoted_words_and_an_ellipsis_splits_an_excerpt():
    assert live.quotes(_row(excerpt="Customers report 80% faster go-lives… and 50% lower costs")) == ["Customers report 80% faster go-lives", "and 50% lower costs"]
    assert live.quotes(_row(title='The page says "80% faster go-lives" with no source')) == ["80% faster go-lives"]
    assert live.quotes(_row(title="Missing meta description")) == []


async def test_seen_visible_in_source_only_not_found_and_not_checked(monkeypatch):
    seen = _fake(monkeypatch)
    rows = [_row(excerpt="Customers report 60% faster go-lives"), _row("hidden", excerpt="Publishing preview placeholder block"), _row("styled", excerpt="Hidden by style: secret offer text"), _row("script", excerpt="Preview placeholder text here"),
            _row("misquote", excerpt="Customers report 80% faster go-lives"), _row("nothing quoted"), _row("elsewhere", excerpt="a long quote on another page", ref="beacon.li/other"), _row("not a page", excerpt="a long quote here", ref="some asset id"),
            _row("sub", excerpt="Customers report 60% faster go-lives", ref="docs.beacon.li/x"), _row("foreign", excerpt="Customers report 60% faster go-lives", ref="evil.example.com/x"), _row("lookalike", excerpt="Customers report 60% faster go-lives", ref="notbeacon.li/x"), _row("internal", excerpt="Customers report 60% faster go-lives", ref="beacon.li.evil.io/x")]
    await live.check("website_sanity", rows)
    got = [(r["title"], (r["meta"] or {}).get("seen")) for r in rows]
    assert got == [("Unsupported figure", "verified_visible"), ("hidden", "in_html_only"), ("styled", "in_html_only"), ("script", "in_html_only"), ("misquote", "not_found"), ("nothing quoted", None), ("elsewhere", "not_found"), ("not a page", None), ("sub", "verified_visible"), ("foreign", "not_checked"), ("lookalike", "not_checked"), ("internal", "not_checked")]
    assert "80%" in rows[4]["meta"]["seen_note"] and "not found on it: 80%" in rows[4]["meta"]["seen_note"]
    assert [r["meta"]["seen_note"] for r in rows[9:]] == ["not our own site"] * 3 and live.label(rows[9]["meta"]) == "Not checked (not our own site)"
    assert sorted({u for u, _, _ in seen}) == ["https://beacon.li/other", "https://beacon.li/pillar/erp", "https://docs.beacon.li/x"]  # no other host is ever fetched and all(p and r for _, p, r in seen)  # one read per page, public mode, raw html
    assert live.label(rows[0]["meta"]) == "Seen on the page" and live.label(rows[1]["meta"]) == "In the page source only, not visible" and live.label(rows[4]["meta"]).startswith("Quoted text not found")
    _fake(monkeypatch, error="page answered 403")
    unread = [_row(excerpt="Customers report 60% faster go-lives")]
    await live.check("site", unread)
    assert unread[0]["meta"]["seen"] == "not_checked" and live.label(unread[0]["meta"]) == "Not checked (the page could not be read (page answered 403))"
    other = [_row(excerpt="Customers report 60% faster go-lives")]
    await live.check("ai_answers", other)
    assert other[0]["meta"] is None  # only the page audits are checked


async def test_a_not_found_finding_is_kept_with_a_verify_first_task_and_a_hidden_one_says_so(db_session, monkeypatch):
    _fake(monkeypatch)
    owner, _ = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await audits_run.load_known(db_session)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "website_sanity"))
    run = AuditRunRecord(audit_id=audit.id, status="running")
    db_session.add(run)
    await db_session.flush()
    raw = {"findings": [{"title": "Unsupported performance figures", "detail": "The page claims 80% faster go-lives.", "excerpt": "Customers report 80% faster go-lives", "asset_ref": PAGE, "fingerprint": "a"},
                        {"title": "Preview placeholder", "detail": "A placeholder block.", "excerpt": "Publishing preview placeholder block", "asset_ref": PAGE, "fingerprint": "b"},
                        {"title": "Real one", "detail": "Quote.", "excerpt": "Customers report 60% faster go-lives", "asset_ref": PAGE, "fingerprint": "c"}]}
    await findings.apply(db_session, audit, run, raw, complete=False)
    await db_session.commit()
    rows = {f.fingerprint[-1:]: f for f in await db_session.scalars(select(FindingRecord))}
    by_title = {f.title: f for f in rows.values()}
    assert by_title["Unsupported performance figures"].meta["seen"] == "not_found" and by_title["Preview placeholder"].meta["seen"] == "in_html_only" and by_title["Real one"].meta["seen"] == "verified_visible"
    titles = {r.title: r.description for r in (await db_session.execute(text("SELECT title, description FROM tasks WHERE source = 'audit_finding'"))).all()}
    verify = next(v for k, v in titles.items() if "Unsupported performance figures" in k)
    assert next(k for k in titles if "Unsupported performance figures" in k).startswith("Verify first: ") and "may have misread" in verify and "Page: https://beacon.li/pillar/erp" in verify
    assert "Only in the page source, not visible" in next(v for k, v in titles.items() if "Preview placeholder" in k)
    assert not next(k for k in titles if "Real one" in k).startswith("Verify first")
