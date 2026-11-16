"""A3-4: the live-article import plans create / skip-existing / refuse, never touches an existing asset, and apply is safe to repeat."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.marketing_assets import articles_import as ai
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.auth import Actor
from tests.gtm.factories import make_user

CSV = (
    "Article URL,Headline,Date Published,Writer,Target Keyword\n"
    "https://www.Beacon.li/blog/new-post/?utm_x=1#top,New post,2026-03-04,Ana,onboarding\n"
    "https://beacon.li/blog/old-post,Whatever the CSV says,2025-01-01,,\n"
    "https://beacon.li/blog/new-post,Same again,2026-03-05,,\n"
    "not a url,Bad one,2026-01-01,,\n"
    "https://beacon.li/blog/bad-date,Bad date,someday,,\n"
    "beacon.li/blog/no-scheme,,,,\n"
    ",Nothing,,,\n"
    "\n"
).encode()


async def _plan(db_session):
    parsed = ai.parse(CSV)
    assert not parsed.problems
    return await ai.build_plan(db_session, parsed.rows)


async def _existing(db_session):
    db_session.add(AssetRecord(asset_key="old-post", title="Old post", kind="article", url="http://BEACON.li/blog/old-post/", status="draft"))
    await db_session.commit()


async def test_dry_run_lists_create_skip_and_refuse_with_reasons(db_session):
    await _existing(db_session)
    lines = await _plan(db_session)
    by_line = {ln.row.line: ln for ln in lines}

    assert [ln.action for ln in lines] == ["create", "skip-existing", "refuse", "refuse", "refuse", "refuse", "refuse"]
    assert by_line[2].norm == "beacon.li/blog/new-post" and by_line[2].asset_key == "new-post" and "utm_source=blog" in by_line[2].tracked and by_line[2].posted_at.date().isoformat() == "2026-03-04"
    assert by_line[3].existing and "left as it is" in by_line[3].reason
    assert "Duplicate of line 2" in by_line[4].reason
    assert "not a web address" in by_line[5].reason and "not a date" in by_line[6].reason and "not a web address" in by_line[7].reason and "No url" in by_line[8].reason
    assert ai.counts(lines) == {"create": 1, "skip-existing": 1, "refuse": 5}


async def test_a_title_is_made_from_the_address_when_the_file_has_none(db_session):
    lines = await ai.build_plan(db_session, ai.parse(b"url\nhttps://beacon.li/blog/how-to-win\n").rows)
    assert lines[0].action == "create" and lines[0].title == "How to win" and lines[0].reason == "Title made from the address."


def test_headers_are_found_below_a_preamble_and_a_file_without_a_url_column_is_reported():
    assert [r.url for r in ai.parse(b"Live articles\n\nLink;Title\nhttps://a.example/x;X\n").rows] == ["https://a.example/x"]
    assert ai.parse(b"title,author\nX,Y\n").problems


async def test_apply_creates_articles_once_and_never_changes_an_existing_asset(db_session):
    await _existing(db_session)
    user = await make_user(db_session, role="admin", email="data@x.example")
    actor = Actor(user_id=user, email="data@x.example", name="Data", role="admin")
    lines = await _plan(db_session)
    seen = []

    class J:
        def add(self, *a, **k):
            seen.append((a[0], a[1]))

    assert (await ai.apply(db_session, actor, lines, J()))["create"] == 1
    assert seen == [("created", "marketing_assets")]
    row = await db_session.scalar(select(AssetRecord).where(AssetRecord.asset_key == "new-post"))
    assert row.kind == "article" and row.status == "posted" and row.author_name == "Ana" and row.posted_at.date().isoformat() == "2026-03-04"
    old = await db_session.scalar(select(AssetRecord).where(AssetRecord.asset_key == "old-post"))
    assert old.title == "Old post" and old.status == "draft" and old.posted_at is None

    again = await _plan(db_session)  # a re-run finds it and skips it
    assert ai.counts(again) == {"create": 0, "skip-existing": 2, "refuse": 5}
    assert len((await db_session.scalars(select(AssetRecord))).all()) == 2
