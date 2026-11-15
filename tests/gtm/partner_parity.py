"""Shared scene for the partner-parity tests (bundle E3): a partner rep, a partner account, a campaign in Partnerships and the same
thing in Sales beside it, so a test can prove a shared Sales feature works on the partner side and doesn't leak across."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.platform import workspace
from gtm.platform.auth import Actor
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_outreach import email_step, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_partner_outreach import _grant, _partner_company


@dataclass
class Side:
    rep: Actor
    company: uuid.UUID
    contact: uuid.UUID
    sequence: uuid.UUID
    enrollment: EnrollmentRecord


async def partner_rep(session, *, inboxes: int = 2) -> Actor:
    rep = await rep_actor(session, inboxes=inboxes)
    await _grant(session, rep.user_id)
    return Actor(user_id=rep.user_id, email=rep.email, name="Shahruk", role="ae", capabilities=frozenset({workspace.CAPABILITY}))


async def partner_side(session, rep: Actor, name: str = "Pia", *, steps: list[StepIn] | None = None, company: uuid.UUID | None = None, enroll: bool = True, **who) -> Side:
    """A person at a partner account, in a Partnerships campaign run by ``rep``. Leaves the session in Partnerships."""
    workspace.scope(session, workspace.PARTNER)
    company = company or await _partner_company(session, "Infosys", ae=rep.user_id)
    contact = await person(session, rep, company, name, assigned_to_id=None, **who)
    sequence = await sequence_with(session, rep, steps or [email_step(), email_step(2)], name=f"Partner {name} {uuid.uuid4().hex[:4]}")
    enrollment = await enrolled(session, rep, sequence, contact) if enroll else None
    return Side(rep, company, contact, sequence, enrollment)  # type: ignore[arg-type]


async def sales_side(session, rep: Actor, name: str = "Sam", *, steps: list[StepIn] | None = None, enroll: bool = True, **who) -> Side:
    """The same in Sales for ``rep``. Leaves the session in Sales."""
    workspace.scope(session, workspace.SALES)
    company = await make_account(session, name="Acme", domain=f"acme{uuid.uuid4().hex[:4]}.com", assigned_to_id=rep.user_id)
    contact = await person(session, rep, company, name, **who)
    sequence = await sequence_with(session, rep, steps or [email_step(), email_step(2)], name=f"Sales {name} {uuid.uuid4().hex[:4]}")
    enrollment = await enrolled(session, rep, sequence, contact) if enroll else None
    return Side(rep, company, contact, sequence, enrollment)  # type: ignore[arg-type]
