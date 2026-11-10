"""Put back what enrich_listed_contacts wrote, from its journal. Shows what it would do unless told to apply.

The journal's "prior" lines hold each person's email, LinkedIn, phone and their statuses as they were before a batch. For each person this restores the
fields the batch asked for, but only a field that still holds a value a provider wrote (its provenance says apollo or studio) and that differs from the
prior one: a value a person has typed or changed since is left alone. It also marks a phone number Apollo has not yet sent as expired, so a late
callback does not fill it again. It does not touch the spend table (the credits were spent), run rows, or anything else, and a field filled by Studio
for another reason is restored only if it is in the batch's list.

    python -m gtm.tools.undo_listed_contacts JOURNAL.jsonl              # what it would put back (the default)
    python -m gtm.tools.undo_listed_contacts JOURNAL.jsonl --apply
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.enrichment.models import PhoneRevealRecord
from gtm.modules.prospects.commands import ENRICHMENT_SOURCES
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import PROVENANCE_KEY, provenance_of
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

FIELDS = ("email", "linkedin_url", "phone")
EXTRA = {"email": ("email_verified", "email_status"), "phone": ("phone_source", "phone_type", "phone_status")}


async def run(path: str, apply_it: bool) -> list[str]:
    prior: dict[str, dict] = {}
    with open(path) as handle:
        for line in handle:
            item = json.loads(line)
            if item.get("event") == "prior":
                for contact_id, values in item["contacts"].items():
                    prior.setdefault(contact_id, values)  # the first look is the real "before"
    lines = []
    async with get_session_factory()() as session:
        for contact_id, values in prior.items():
            person = await session.get(ProspectRecord, uuid.UUID(contact_id))
            if person is None:
                lines.append(f"{contact_id}: gone")
                continue
            marks = provenance_of(person)
            changed = []
            for name in values.get("wanted", []):
                if name not in FIELDS or getattr(person, name) == values.get(name):
                    continue
                mark = marks.get(name)
                if mark is None or mark.source not in ENRICHMENT_SOURCES:
                    lines.append(f"{contact_id}: {name} left alone (changed by a person since)")
                    continue
                changed.append(name)
                if apply_it:
                    setattr(person, name, values.get(name))
                    for extra in EXTRA.get(name, ()):
                        if extra in values and values[extra] is not None:
                            setattr(person, extra, values[extra])
                    data = dict(person.enrichment_data or {})
                    data[PROVENANCE_KEY] = {k: v for k, v in (data.get(PROVENANCE_KEY) or {}).items() if k != name}
                    data["review_flags"] = {k: v for k, v in (data.get("review_flags") or {}).items() if k != name}
                    person.enrichment_data = data
                    person.updated_at = utc_now_naive()
            if changed:
                lines.append(f"{contact_id}: {'put back' if apply_it else 'would put back'} {', '.join(changed)}")
            if apply_it and "phone" in values.get("wanted", []):
                for reveal in (await session.scalars(select(PhoneRevealRecord).where(PhoneRevealRecord.contact_id == person.id, PhoneRevealRecord.status == "pending"))).all():
                    reveal.status, reveal.resolved_at = "none", utc_now_naive()
        if apply_it:
            await session.commit()
        else:
            await session.rollback()
    lines.append(f"{len(prior)} people in the journal.")
    return lines


async def main(path: str, apply_it: bool) -> None:
    print("\n".join(await run(path, apply_it)))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("journal")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.journal, args.apply))
