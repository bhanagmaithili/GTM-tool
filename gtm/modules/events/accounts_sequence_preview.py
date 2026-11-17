"""A read-only look at who a sequence start would pick, before anyone presses Start.

It picks people with the same helper as the real start and runs the sequence page's own enrol check on them, so a new rule (an account hold, say)
shows up here as soon as it applies to a real start. It writes nothing: no enrolment, no activity, no history.
"""
from __future__ import annotations

import uuid

from gtm.modules.accounts.customers import customers_among
from gtm.modules.events import accounts_dnc as dnc
from gtm.modules.events import accounts_invites as invites_of
from gtm.modules.events import accounts_sequences as sequences
from gtm.modules.events.accounts_schemas import SequenceInvite, SequencePreview, SequencePreviewCounts, SequencePreviewPerson, SequenceStartIn
from gtm.modules.prospects.ceo import is_ceo
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences import rules
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.schemas import PersonRef
from sqlalchemy.ext.asyncio import AsyncSession

CHUNK = 500
OPEN_DEAL = ("open_deal", "on_deal")


async def preview(session: AsyncSession, actor: Actor, event_id: uuid.UUID, body: SequenceStartIn, *, own_only: bool = False) -> SequencePreview:
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else; switch back to add people.")
    picked = await sequences.choose(session, actor, event_id, body, own_only=own_only)
    sequence = picked.sequence
    if sequence.status != "active" or sequence.current_version_id is None:
        raise Unprocessable("Publish the sequence (and set it live) before adding people.")
    if await sequence_enroll.closed_to_new_people(session, sequence):
        raise Unprocessable("This sequence sends on its own, so nobody new can join it. Copy it to make a reviewed one.")
    ids = [p.id for p in picked.people]
    checks = {}
    for at in range(0, len(ids), CHUNK):
        for c in await sequence_enroll.check(session, actor, sequence.id, ids[at:at + CHUNK]):
            checks[c.prospect_id] = c
    customers = await customers_among(session, {p.company_id for p in picked.people if p.company_id})
    out: list[SequencePreviewPerson] = []
    for p in picked.people:
        c = checks.get(p.id)
        ok = c is not None and c.ok
        flags = []
        if p.company_id in customers:
            flags.append("customer")
        if is_ceo(p.title):
            flags.append("ceo")
        if not rules.senior_enough(p):
            flags.append("below_director")
        if ok and c is not None and any(b in OPEN_DEAL for b in c.blockers):
            flags.append("open_deal")
        out.append(SequencePreviewPerson(prospect_id=p.id, name=sequences.person_name(p), title=p.title, account_id=p.company_id, account_name=picked.account_names.get(p.company_id),
                                         status="will_start" if ok else "left_out", reason=None if ok else ((c.reason if c else None) or "Not added."), flags=flags))  # type: ignore[arg-type]
    out += [SequencePreviewPerson(prospect_id=p.id, name=sequences.person_name(p), title=p.title, account_id=p.company_id, account_name=picked.account_names.get(p.company_id),
                                  status="left_out", reason=sequences.PARTNER_ONLY) for p in picked.partner]
    out += [SequencePreviewPerson(prospect_id=p.id, name=sequences.person_name(p), title=p.title, account_id=p.company_id, account_name=picked.account_names.get(p.company_id),
                                  status="left_out", reason=dnc.REASON) for p in picked.on_dnc]
    will = sum(1 for o in out if o.status == "will_start")
    have = await invites_of.already_made(session, event_id, picked.invites)
    shown = [SequenceInvite(account_id=i.account_id, account_name=i.account_name, owner=PersonRef(id=i.owner_id, name=i.owner_name), task_made=i.account_id not in have) for i in picked.invites]
    return SequencePreview(group=body.group, sequence_id=sequence.id, counts=SequencePreviewCounts(people=len(out), will_start=will, left_out=len(out) - will, accounts=len(picked.accounts), invites=len(shown)), people=out, invites=shown)
