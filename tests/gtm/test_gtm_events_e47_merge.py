"""E47-1: event merge fields and the bracket-placeholder publish check. Sends nothing; every date is fixed, none reads the clock."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

from sqlalchemy import update

from gtm.modules.events.models import EventRecord
from gtm.modules.sequences import event_merge, merge, template_writer
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_events_foundation import new_event


def test_event_dates_and_the_deal_topic_read_as_words():
    assert event_merge.dates_text(date(2026, 12, 1), date(2026, 12, 3)) == "1-3 Dec 2026"
    assert event_merge.dates_text(date(2026, 11, 30), date(2026, 12, 2)) == "30 Nov - 2 Dec 2026"
    assert event_merge.dates_text(date(2026, 12, 1), None) == "1 Dec 2026" and event_merge.dates_text(None, None) == ""
    assert event_merge.topic_of("Acme - Document automation") == "Document automation" and event_merge.topic_of("Acme") == "Acme"
    assert event_merge.touch_text(datetime(2026, 10, 3), "email") == "3 Oct 2026 (email)" and event_merge.touch_text(None, None) == ""


def test_the_event_fields_are_known_merge_fields():
    text = "Hi {{first_name}}, see you at {{event_name}} ({{event_dates}}) {{event_stand}} {{event_pass_offer}} {{last_touch}} {{deal_topic}}"
    assert merge.unknown_fields(text) == []
    assert merge.unknown_fields("{{event_boothh}}") == ["event_boothh"]


def test_a_bracketed_placeholder_is_found_but_fields_ai_pieces_and_links_are_not():
    step = SimpleNamespace(subject="Join us at {{event_name}}", body="Hi {{first_name}}, our [pass offer] is [link](https://x.example) and {{ai: one sentence about their work}}", notes=None, variant_b=None)
    assert merge.bracket_gaps([step]) == ["Step 1: [pass offer]"]
    other = SimpleNamespace(subject="Hi", body="All filled in {{first_name}}", notes=None, variant_b={"subject": "Hi [Company]"})
    assert merge.bracket_gaps([other]) == ["Step 1: [Company]"]


async def test_an_event_enrollment_gets_the_event_values_and_any_other_enrollment_gets_none(db_session):
    admin = await make_user(db_session, role="admin")
    event_id = (await new_event(db_session, admin)).id
    await db_session.execute(update(EventRecord).where(EventRecord.id == event_id).values(stand="B12", pass_offer="two free passes"))
    account = await make_account(db_session, name="Acme", domain="acme.com")
    await make_deal(db_session, account, name="Acme - Document automation")
    person = await make_prospect(db_session, account, last_touched_at=datetime(2026, 10, 3), last_channel="email")
    await db_session.commit()
    db_session.expire_all()
    values = await event_merge.fill(db_session, SimpleNamespace(event_id=event_id, contact_id=person), {"first_name": "Pat"})
    assert values["first_name"] == "Pat" and values["event_name"] == "Example Summit" and values["event_dates"] == "1-3 Dec 2026"
    assert (values["event_stand"], values["event_pass_offer"], values["last_touch"], values["deal_topic"]) == ("B12", "two free passes", "3 Oct 2026 (email)", "Document automation")
    plain = await event_merge.fill(db_session, SimpleNamespace(event_id=None, contact_id=person), {"first_name": "Pat"})
    assert plain == {"first_name": "Pat"}  # no event fields: a step that uses one is held back, never sent with a gap


def test_the_template_writer_is_offered_the_event_fields_in_marketing_only():
    base = ["first_name", "last_name", "company", "title", "sender_first_name", "sender_name"]
    keys = lambda of: [one.key for one in template_writer.variables(of)]  # noqa: E731
    assert keys("sales") == base and keys("partner") == base  # Sales and Partnerships see what they always did
    assert keys("marketing") == [*base, *template_writer.EVENT_FIELDS]
