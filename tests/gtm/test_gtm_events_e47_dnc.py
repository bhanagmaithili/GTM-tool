"""E47-2: the event's do-not-contact list is kept once and matches by email, email domain or company domain. Nothing is sent; no date is read."""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select

from gtm.modules.events import accounts_dnc as dnc
from gtm.modules.events.accounts_models import EventDncRecord
from gtm.modules.events.accounts_schemas import ImportIn
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, new_event


def test_the_list_matches_an_email_its_domain_or_the_company_domain():
    domains, emails = dnc.read(ImportIn(do_not_contact=["Acme.com", "ada@beta.io"], do_not_contact_text="gamma.org; delta@d.io\n"))
    assert domains == {"acme.com", "gamma.org"} and emails == {"ada@beta.io", "delta@d.io"}
    person = lambda e: SimpleNamespace(email=e)  # noqa: E731
    assert dnc.blocked(person("ada@beta.io"), None, domains, emails) and dnc.blocked(person("x@mail.acme.com"), None, domains, emails)
    assert dnc.blocked(person("x@fine.com"), "www.gamma.org", domains, emails) and not dnc.blocked(person("x@fine.com"), "fine.com", domains, emails)


async def test_an_import_commit_keeps_the_list_once(db_session):
    admin = await make_user(db_session, role="admin")
    event_id = (await new_event(db_session, admin)).id
    body = ImportIn(do_not_contact=["acme.com", "ada@beta.io"], filename="dnc.csv")
    assert await dnc.save(db_session, event_id, body, admin, NOW) == 2
    await dnc.save(db_session, event_id, body, admin, NOW)  # again: nothing doubles
    assert len((await db_session.scalars(select(EventDncRecord).where(EventDncRecord.event_id == event_id))).all()) == 2
    assert await dnc.listed(db_session, event_id) == ({"acme.com"}, {"ada@beta.io"})
