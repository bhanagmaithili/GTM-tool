"""Approved facts (P-27): a run with no account that names a customer in its theme, notes or title, where all of that customer's facts are anonymised, never sends the customer's name to Studio:
not in the facts, the theme, the notes, the title, the sequence's words, or the package call. A customer with a named fact keeps its name. Studio is never called."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.client_facts import brief
from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run


async def _approved(api, mine, theirs, account, claim, *, named):
    made = await api.post(URL, headers=mine, json={"account_id": str(account), "claim": claim, "value": "4 weeks", "source_url": f"{SOURCE}/{uuid.uuid4().hex[:6]}", "named": named})
    assert made.status_code == 201, made.text
    assert (await api.post(f"{URL}/{made.json()['id']}/approve", headers=theirs)).status_code == 200


async def test_hidden_names_are_those_of_customers_whose_chosen_facts_are_all_anonymised(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    keka, darwin = await make_account(db_session, name="Keka HR Technologies"), await make_account(db_session, name="Darwinbox")
    await _approved(api, mine, theirs, keka, "A mid-size HRTech cut setup to 4 weeks", named=False)
    await _approved(api, mine, theirs, darwin, "Darwinbox went live in 6 weeks", named=True)
    assert "Keka" in (await brief.for_brief(db_session, None, "Why Keka switched")).hidden
    assert (await brief.for_brief(db_session, None, "Why Darwinbox switched")).hidden == []  # a named customer keeps its name
    everything = await brief.for_brief(db_session, None, "no customer here")
    assert "Keka" in everything.hidden and "Darwinbox" not in everything.hidden


async def test_a_theme_naming_an_anonymised_customer_never_reaches_studio_in_the_draft_or_the_package_call(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    keka = await make_account(db_session, name="Keka HR Technologies")
    await _approved(api, mine, theirs, keka, "A mid-size HRTech cut setup to 4 weeks", named=False)
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "Why Keka HR switched", "notes": "Keka asked for 4 weeks"})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)
    draft = (await db_session.scalars(select(StudioRunRecord))).one()
    sent = await agent.build(db_session, draft, datetime(2026, 11, 19))
    assert "keka" not in json.dumps(sent).lower() and [f["named"] for f in sent["approved_facts"]] == [False]
    assert sent["request"]["theme"] == "Why a customer switched" and sent["theme"] == "Why a customer switched"
    slot = await db_session.get(StudioJobSlotRecord, agent.SLOTS["pipeline"])
    package = agent._queue(db_session, await db_session.get(ContentRunRecord, uuid.UUID(run["id"])), agent="pipeline", stage="package", now=datetime(2026, 11, 19), extra={"piece_id": draft.request["piece_id"]}, slot=slot)  # type: ignore[arg-type]
    assert "keka" not in json.dumps(await agent.build(db_session, package, datetime(2026, 11, 19))).lower()
    assert "keka" not in json.dumps(await pipeline.payload(db_session, None, asset_type="page", channel=None, program=None, theme="Keka story", notes=None)).lower()
