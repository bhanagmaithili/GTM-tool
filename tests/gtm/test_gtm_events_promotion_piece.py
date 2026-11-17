"""E46-3: a promotion item opens a linked Review and send piece (once) and shows where it stands. Nothing is published or sent."""

from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord
from tests.gtm.test_gtm_events_logistics import actors, an_event, url


async def promo(api, head, event, **body):
    made = await api.post(
        url(event, "/promotions"), json={"type": "post", "title": "Launch post", **body}, headers=head["marketing"]
    )
    assert made.status_code == 201, made.text
    return next(p for p in made.json()["promotions"] if p["title"] == (body.get("title") or "Launch post"))  # the list order is by due date then creation: pick the new one by its title


async def test_opening_a_piece_links_it_once_and_the_item_reads_its_status_back(api, db_session):
    users, head = await actors(db_session)
    await db_session.execute(
        text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"),
        {"id": users["marketing"]},
    )
    event = await an_event(db_session, name="Test Summit")
    await db_session.commit()
    item = await promo(api, head, event)
    assert item["piece"] is None and item["status"] == "planned"
    opened = await api.post(url(event, f"/promotions/{item['id']}/piece"), headers=head["marketing"])
    assert opened.status_code == 200, opened.text
    row = opened.json()["promotions"][0]
    assert row["piece"]["status"] == "draft" and row["status"] == "in_progress"
    again = await api.post(url(event, f"/promotions/{item['id']}/piece"), headers=head["marketing"])
    assert again.json()["promotions"][0]["piece"]["id"] == row["piece"]["id"]  # asking again returns the same piece
    pieces = (
        await db_session.scalars(
            select(ContentPieceRecord).where(ContentPieceRecord.title == "Test Summit: Launch post")
        )
    ).all()
    assert [(p.kind, p.status, p.author_id) for p in pieces] == [("post", "draft", users["marketing"])]
    await db_session.execute(
        text(
            "UPDATE content_pieces SET status = 'posted', posted_url = 'https://example.com/p', posted_at = now() WHERE id = :id"
        ),
        {"id": row["piece"]["id"]},
    )
    await db_session.commit()
    read = (await api.get(url(event), headers=head["marketing"])).json()["promotions"][0]["piece"]
    assert (read["status"], read["posted_url"]) == ("posted", "https://example.com/p")


async def test_the_piece_kind_follows_the_item_type_and_people_outside_marketing_cannot_open_one(api, db_session):
    users, head = await actors(db_session)
    await db_session.execute(
        text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"),
        {"id": users["marketing"]},
    )
    event = await an_event(db_session)
    await db_session.commit()
    ad = await promo(api, head, event, type="ad", title="Booth ad")
    landing = await promo(api, head, event, type="landing", title="Page")
    for item in (ad, landing):
        assert (
            await api.post(url(event, f"/promotions/{item['id']}/piece"), headers=head["marketing"])
        ).status_code == 200
    kinds = dict((await db_session.execute(select(ContentPieceRecord.title, ContentPieceRecord.kind))).all())
    assert kinds[f"{event.name}: Booth ad"] == "ad_copy" and kinds[f"{event.name}: Page"] == "page"
    blocked = await api.post(url(event, f"/promotions/{ad['id']}/piece"), headers=head["ae"])
    assert blocked.status_code == 403
