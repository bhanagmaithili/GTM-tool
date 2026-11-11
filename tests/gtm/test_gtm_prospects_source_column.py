"""The Prospects list's noise rule reads the generated enrichment_source column (402) instead of the enrichment_data blob: the same rows."""
from __future__ import annotations

from sqlalchemy import and_, func, or_, select

from gtm.modules.prospects import repo
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.vocabulary import GENERIC_LAST_NAME_TOKENS, MANUAL_SOURCES, NOISE_SOURCES, ROLE_EMAIL_PATTERNS
from tests.gtm.factories import make_account, make_prospect


def _legacy():
    """The rule as it was: jsonb containment on the blob."""
    data = P.enrichment_data
    manual = or_(*[data.contains({"source": source}) for source in MANUAL_SOURCES])
    email = func.lower(func.coalesce(P.email, ""))
    placeholder = and_(func.lower(func.coalesce(P.last_name, "")).in_(GENERIC_LAST_NAME_TOKENS), or_(P.title.is_(None), P.title == ""), or_(P.linkedin_url.is_(None), P.linkedin_url == ""))
    role = and_(P.email.is_not(None), or_(*[email.like(pattern) for pattern in ROLE_EMAIL_PATTERNS]))
    quiet = or_(data.is_(None), and_(*[~data.contains({"source": source}) for source in NOISE_SOURCES]))
    return or_(manual, and_(~email.like("zippy+%@beacon.li"), ~role, ~placeholder, quiet))


async def test_the_source_column_gives_the_same_visible_prospects_as_the_blob(db_session):
    account = await make_account(db_session, name="Source Co")
    blobs = [
        None, {}, {"source": "manual_prospect"}, {"source": "prospect_csv_upload"}, {"source": "clickup_import_placeholder"}, {"source": "personal_email_sync"},
        {"source": "apollo"}, {"source": ["manual_prospect"]}, {"source": 7}, {"other": "manual_prospect"}, {"source": None},
    ]
    for i, blob in enumerate(blobs):
        await make_prospect(db_session, account, first_name=f"P{i}", email=f"p{i}@sourceco.example", enrichment_data=blob)
    await make_prospect(db_session, account, first_name="Role", email="info@sourceco.example", enrichment_data={"source": "manual_prospect"})
    await make_prospect(db_session, account, first_name="Role2", email="sales@sourceco.example", enrichment_data={"source": "apollo"})
    await db_session.commit()

    old = set((await db_session.scalars(select(P.id).where(_legacy()))).all())
    new = set((await db_session.scalars(select(P.id).where(repo._hygiene()))).all())
    assert new == old and 0 < len(new) < len(blobs) + 2
    assert (await db_session.scalar(select(P.enrichment_source).where(P.first_name == "P2"))) == "manual_prospect"
