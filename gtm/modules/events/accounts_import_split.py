"""The importer's "What is in this list" split, counted before anything is committed.

Same groups and flags as the review queue and its reasons panel (accounts_flags), read in batch for the rows that would be added. Reads only.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_flags as flags_lib
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_schemas import ImportSplit, ImportSplitCount

_GROUP_LABELS = {"not_in_crm": "Not in the CRM yet", v.NEW: "In the CRM, new to Beacon", v.PROSPECTED: "Already prospected", v.ACTIVE_DEAL: "Open deal", v.CUSTOMER: "Customers (Closed Won)"}


async def split_of(session: AsyncSession, planned) -> ImportSplit:  # planned: accounts_import.Plan
    adding = [i for i in planned.items if i.add]
    facts = await flags_lib.facts_of(session, [i.line.account_id for i in adding])
    groups = {k: 0 for k in _GROUP_LABELS}
    flags = {k: 0 for k in ("set_aside", "hold", "cold", "partner_only", "people_stopped", "no_owner", "loose_match")}
    matched = 0
    for item in adding:
        found = facts.get(item.line.account_id) if item.line.account_id else None
        if found is None:
            groups["not_in_crm"] += 1
            flags["loose_match"] += 1 if item.line.outcome == "suggest" else 0
        else:
            matched += 1
            groups[found.state.group] += 1
            flags["set_aside"] += found.set_aside
            flags["hold"] += found.hold is not None or found.deal_on_hold
            flags["cold"] += found.status == "cold"
            flags["partner_only"] += found.partner_only
            flags["people_stopped"] += bool(found.do_not_contact or found.unsubscribed)
        flags["no_owner"] += not item.owner_ae and not item.owner_sdr
    labels = {"set_aside": "Set aside (not a fit, do not disturb)", "hold": "On hold (account or deal)", "cold": "Cold", "partner_only": "Partnerships-only", "people_stopped": "Accounts with do-not-contact people", "no_owner": "No AE or SDR", "loose_match": "Loose-name matches (suggestions only)"}
    return ImportSplit(
        considered=len(adding), matched=matched, not_in_crm=len(adding) - matched, groups=[ImportSplitCount(key=k, label=_GROUP_LABELS[k], count=n) for k, n in groups.items()],
        flags=[ImportSplitCount(key=k, label=labels[k], count=int(n)) for k, n in flags.items()],
    )  # fmt: skip
