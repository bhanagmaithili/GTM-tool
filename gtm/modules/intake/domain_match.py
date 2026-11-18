"""Which account a lead's web address belongs to: the account's own domain, then one of its other domains (a rebrand keeps matching, as Account Sourcing does), then the company's main domain when the lead came from a subdomain (mail.acme.com is acme.com).

One rule for the inbox row, Review, the auto-accept guard and the research step, so an alias or subdomain never reads as a new company and never makes a second one."""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy import cast as sa_cast
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord

SECOND_LEVEL = frozenset({"co", "com", "org", "net", "gov", "edu", "ac", "ltd"})  # co.uk, com.au, ...: not a company's own domain
# Hosts many unrelated companies share: a lead from acme.github.io must never "match" another company's account through the shared parent. They are never used as a parent;
# an account whose own or other domain IS one of these still matches exactly.
SHARED_HOSTS = frozenset({
    "github.io", "gitlab.io", "vercel.app", "netlify.app", "herokuapp.com", "amazonaws.com", "cloudfront.net", "web.app", "firebaseapp.com", "appspot.com", "azurewebsites.net", "azurestaticapps.net",
    "blogspot.com", "wordpress.com", "wixsite.com", "squarespace.com", "weebly.com", "medium.com", "substack.com", "notion.site", "framer.website", "framer.app", "webflow.io", "pages.dev", "workers.dev",
    "onrender.com", "fly.dev", "railway.app", "glitch.me", "repl.co", "ngrok.io", "hubspotpagebuilder.com", "mailchimpsites.com", "carrd.co", "bubbleapps.io", "myshopify.com",
    "sharepoint.com", "force.com", "googleusercontent.com",
})  # fmt: skip


def parents(domain: str) -> list[str]:
    """The domain's parents, nearest first: mail.eu.acme.com -> eu.acme.com, acme.com. A bare registrable domain has none."""
    labels = domain.strip().lower().strip(".").split(".")
    out = []
    while len(labels) > 2:
        labels = labels[1:]
        if len(labels) == 2 and labels[0] in SECOND_LEVEL and len(labels[1]) == 2:
            break  # co.uk
        if ".".join(labels) in SHARED_HOSTS:
            break  # nothing above a shared host is the company's
        out.append(".".join(labels))
    return out


async def find(session: AsyncSession, domains: set[str]) -> dict[str, AccountRecord]:
    """For each domain, its account if any: its own domain first, then another domain of an account, then a parent domain. Never a deleted or merged account."""
    wanted = {d.strip().lower() for d in domains if d and d.strip()}
    if not wanted:
        return {}
    every = set(wanted)
    for d in wanted:
        every.update(parents(d))
    # One set-based query for the whole page: the indexed lower(domain) lookup, and ONE jsonb "has any of these" test on the other domains (not one test per candidate).
    rows = (await session.scalars(select(AccountRecord).where(
        AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None),
        or_(func.lower(AccountRecord.domain).in_(every), func.coalesce(AccountRecord.additional_domains, sa_cast("[]", JSONB)).has_any(array(sorted(every)))),
    ).order_by(AccountRecord.id))).all()  # fmt: skip
    own: dict[str, AccountRecord] = {}
    other: dict[str, AccountRecord] = {}
    for row in rows:
        own.setdefault((row.domain or "").strip().lower(), row)
        for extra in row.additional_domains or []:
            other.setdefault(str(extra).strip().lower(), row)
    found: dict[str, AccountRecord] = {}
    for d in wanted:
        for candidate in (d, *parents(d)):
            if (hit := own.get(candidate) or other.get(candidate)) is not None:
                found[d] = hit
                break
    return found


async def find_one(session: AsyncSession, domain: str | None) -> AccountRecord | None:
    return (await find(session, {domain or ""})).get((domain or "").strip().lower())
