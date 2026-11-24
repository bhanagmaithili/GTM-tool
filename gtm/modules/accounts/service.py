"""Account commands and queries: the only code in gtm that writes the account tables."""
from __future__ import annotations

import uuid
from datetime import datetime
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo, summary
from gtm.modules.accounts.agents import sourcing_facts, sourcing_marks
from gtm.modules.accounts.icp import Firmographics, score
from gtm.modules.accounts.marketing import is_shared, may_edit
from gtm.modules.accounts import held_domains, icp_verdict
from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts.models import AccountRecord, AccountStatusChange, SourcingBatch
from gtm.modules.accounts.repo import AccountFilters, ListRow
from gtm.modules.accounts.schemas import AccountDetail, AccountListItem, AccountPatch, AccountSort, AccountSummary, PersonRef
from gtm.modules.accounts.vocabulary import DISPOSITION_LABELS, LANE_LABELS, UNRESOLVED_DOMAIN_SUFFIX, engagement_of
from gtm.modules.deals import owners
from gtm.modules.timeline import account_outreach
from gtm.platform.audit import bind_actor, history as audit_history
from gtm.platform.schemas import FieldSource, HistoryEntry
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Page, PageParams
from gtm.platform.types import utc_now_naive

PROVENANCE_KEY = "_provenance"
# Status and reason history comes from account_status_history, with its reason.
_STATUS_FIELDS = {"account_status", "account_status_reason"}
# Bookkeeping that the record page already shows elsewhere (the enrichment card, the Zippy ID).
_UNLISTED_FIELDS = _STATUS_FIELDS | {"enriched_at", "email_cc_alias", "motion_set_at", "motion_set_by_id", "assigned_at"}


def _person(user: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=user.id, name=user.name) if user else None


def _owner(user: UserRecord | None) -> PersonRef | None:
    """An account's AE or SDR. Someone who's been deactivated shows as Former user (spec 45.5)."""
    return owners.ref(user, user.id if user else None)


def _list_item(row: ListRow, outreach: dict[str, Any] | None = None) -> AccountListItem:
    account = row.account
    facts = sourcing_facts(row.agents)
    return AccountListItem(
        id=account.id,
        name=account.name,
        domain=account.domain,
        domain_unresolved=account.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX),
        industry=account.industry or facts["industry"],
        headquarters=account.headquarters or facts["headquarters"],
        employee_count=account.employee_count if account.employee_count is not None else facts["employee_count"],
        funding_stage=account.funding_stage or facts["funding_stage"],
        icp_score=account.icp_score,
        sourcing_tier=row.agents.tier,
        sourcing_fit=row.agents.fit,
        agent_intent_score=row.agents.intent_score,
        agent_intent_trend=row.agents.intent_trend,
        high_intent_title=row.agents.alert_title,
        icp_tier=account.icp_tier,
        account_status=row.status,
        disposition=account.disposition,
        recommended_outreach_lane=account.recommended_outreach_lane,
        priority_tag=account.priority_tag,
        motion=account.motion or None,
        motion_label=account_motion.label(account.motion),
        abm_tier=account.abm_tier or None, events=list(account.events or []),
        lead_origin=account.lead_origin,
        marketing_channel=account.marketing_channel,
        marketing_attribution=account.marketing_attribution or None,
        shared=is_shared(account),
        owner=_owner(row.owner),
        sdr=_owner(row.sdr),
        prospect_count=row.prospects,
        assigned_at=account.assigned_at,
        enriched_at=account.enriched_at,
        created_at=account.created_at, updated_at=account.updated_at,
        intent_score=row.intent_score,
        intent=engagement_of(row.intent_score),
        journey_stage=row.journey_stage,
        last_touch_at=row.last_touch_at,
        held_for_rep_data=row.held,
        is_customer=row.customer,
        outreach=outreach,
    )


def _parse_at(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).removesuffix("Z")) if value else None
    except ValueError:
        return None


def provenance_of(account: AccountRecord) -> dict[str, FieldSource]:
    """Where each field's value came from ("manual", "apollo", "import", …) and when."""
    sources = account.enrichment_sources if isinstance(account.enrichment_sources, dict) else {}
    marks = sources.get(PROVENANCE_KEY)
    if not isinstance(marks, dict):
        return {}
    return {
        name: FieldSource(source=str(mark["source"]), at=_parse_at(mark.get("at")))
        for name, mark in marks.items()
        if isinstance(mark, dict) and mark.get("source")
    }


def _technologies(tech_stack: Any) -> list[str]:
    if isinstance(tech_stack, list):
        return [str(item) for item in tech_stack if item]
    if isinstance(tech_stack, dict):
        return [str(key) for key in tech_stack]
    return []


_EDIT_RULE = (AccountRecord.id, AccountRecord.assigned_to_id, AccountRecord.sdr_id, AccountRecord.marketing_ae_id,
              AccountRecord.marketing_sdr_id, AccountRecord.lead_origin, AccountRecord.marketing_shared_at)  # fmt: skip


async def ensure_can_edit(session: AsyncSession, actor: Actor, account_id: uuid.UUID) -> None:
    """Same rule as the legacy app (accounts/marketing.py may_edit): its owners, an admin, or marketing on its accounts."""
    row = (await session.execute(select(*_EDIT_RULE).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None)))).first()
    if row is None:
        raise NotFound("This account doesn't exist or was deleted.")
    if not may_edit(actor, row):
        raise Forbidden("Only the account's AE or SDR, or an admin, can edit it.")


async def editable_ids(session: AsyncSession, actor: Actor, account_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """The accounts among these that exist and the actor may edit, in the order given."""
    rows = await session.execute(select(*_EDIT_RULE).where(AccountRecord.id.in_(account_ids), AccountRecord.deleted_at.is_(None)))
    allowed = {row.id for row in rows if may_edit(actor, row)}
    return [account_id for account_id in dict.fromkeys(account_ids) if account_id in allowed]


async def list_accounts(
    session: AsyncSession, filters: AccountFilters, sort: AccountSort, paging: PageParams
) -> Page[AccountListItem]:
    rows, total = await repo.list_page(session, filters, sort, paging.limit, paging.offset)
    outreach = await account_outreach.for_accounts(session, [row.account.id for row in rows], utc_now_naive())
    return Page(
        items=[_list_item(row, outreach.get(row.account.id)) for row in rows], total=total, limit=paging.limit, offset=paging.offset
    )


async def summarize(session: AsyncSession, filters: AccountFilters) -> AccountSummary:
    return AccountSummary(**await summary.summarize(session, filters))


async def get_account(session: AsyncSession, account_id: uuid.UUID) -> AccountDetail:
    """The account page's read."""
    found = await repo.get_with_people(session, account_id)
    if found is None:
        raise NotFound("This account doesn't exist or was deleted.")
    account, owner, sdr = found
    prospects, deals = await repo.counts_for(session, account_id)
    row = ListRow(account, owner, sdr, prospects, *await repo.signals_for(session, account_id))
    base = _list_item(row).model_dump()
    pair = [account.marketing_ae_id, account.marketing_sdr_id] if is_shared(account) else []
    people = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_([i for i in pair if i])))} if any(pair) else {}
    return AccountDetail(
        **base,
        marketing_owner=_owner(people.get(account.marketing_ae_id)) if pair else None,
        marketing_sdr=_owner(people.get(account.marketing_sdr_id)) if pair else None,
        additional_domains=[str(d) for d in account.additional_domains or []],
        vertical=account.vertical,
        region=account.region,
        ownership_stage=account.ownership_stage,
        description=account.description,
        tech_stack=_technologies(account.tech_stack),
        account_thesis=account.account_thesis,
        why_now=account.why_now,
        beacon_angle=account.beacon_angle,
        outbound_summary=account.outbound_summary,
        rep_feedback=account.rep_feedback,
        pe_investors=account.pe_investors,
        vc_investors=account.vc_investors,
        strategic_investors=account.strategic_investors,
        account_status_reason=account.account_status_reason,
        use_case=[str(u) for u in account.use_case or []],
        created_by_name=account.created_by_name,
        deal_count=deals,
        provenance={**sourcing_marks(account, row.agents), **provenance_of(account)},
        version=account.version,
    )


def _clean(changes: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in changes.items():
        if isinstance(value, str):
            value = value.strip() or None
        cleaned[key] = value
    if cleaned.get("name", "") is None:
        raise Unprocessable("An account needs a name.")
    if cleaned.get("disposition") not in (None, *DISPOSITION_LABELS):
        raise Unprocessable("Unknown disposition.")
    if cleaned.get("recommended_outreach_lane") not in (None, *LANE_LABELS):
        raise Unprocessable("Unknown outreach lane.")
    if "use_case" in cleaned and cleaned["use_case"] is None:
        cleaned["use_case"] = []
    return cleaned


def mark_provenance(account: AccountRecord, fields: list[str], source: str, by: uuid.UUID | None = None) -> None:
    sources = dict(account.enrichment_sources or {})
    marks = dict(sources.get(PROVENANCE_KEY) or {})
    at = utc_now_naive().isoformat() + "Z"
    for name in fields:
        marks[name] = {"source": source, "at": at, **({"by": str(by)} if by else {})}
    sources[PROVENANCE_KEY] = marks
    account.enrichment_sources = sources


async def update_account(
    session: AsyncSession, actor: Actor, account_id: uuid.UUID, patch: AccountPatch, *, source: str = "manual"
) -> AccountDetail:
    """Save the fields that changed, each marked with where it came from ("manual", or "linkedin" from the extension)."""
    account = await session.get(AccountRecord, account_id, with_for_update=True, populate_existing=True)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    if account.version != patch.version:
        raise Conflict(
            "Someone else changed this account while you were editing. Reload to see their changes.",
            current_version=account.version,
        )
    changes = {
        key: value
        for key, value in _clean(patch.model_dump(exclude_unset=True, exclude={"version"})).items()
        if getattr(account, key) != value
    }
    if changes:
        await bind_actor(session, actor.user_id)
        for key, value in changes.items():
            setattr(account, key, value)
        mark_provenance(account, list(changes), source, actor.user_id)
        account.updated_at = utc_now_naive()
        await session.commit()
        await session.refresh(account, ["version"])
    return await get_account(session, account_id)


def may_change_motion(actor: Actor, owner_id: uuid.UUID | None) -> bool:
    """Admins, and the account's owner (its AE)."""
    return actor.is_admin or (owner_id is not None and actor.user_id == owner_id)


async def change_motion(session: AsyncSession, actor: Actor, account_id: uuid.UUID, motion: str | None, reason: str | None) -> AccountDetail:
    """A person's change of the Sales motion: admins and the account's AE only. It is kept: sourcing never overwrites it."""
    account = await session.get(AccountRecord, account_id, with_for_update=True, populate_existing=True)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    if not may_change_motion(actor, account.assigned_to_id):
        raise Forbidden("Only an admin or the account's AE can change its motion.")
    await bind_actor(session, actor.user_id)
    await account_motion.set_motion(session, account, "sales", motion, actor.user_id, reason)
    await session.commit()
    return await get_account(session, account_id)


async def get_history(session: AsyncSession, account_id: uuid.UUID, *, limit: int = 50) -> list[HistoryEntry]:
    entries: list[tuple[HistoryEntry, uuid.UUID | None]] = []
    for row in await audit_history(session, "companies", account_id, limit=limit):
        if row.action == "update":
            changes = {k: v for k, v in (row.changes or {}).items() if k not in _UNLISTED_FIELDS}
            if not changes:
                continue
            entry = HistoryEntry(occurred_at=row.occurred_at, actor=None, kind="changed", changes=changes)
        else:
            entry = HistoryEntry(occurred_at=row.occurred_at, actor=None, kind="created" if row.action == "insert" else "deleted")
        entries.append((entry, row.actor_id))
    statuses = await session.scalars(
        select(AccountStatusChange)
        .where(AccountStatusChange.company_id == account_id)
        .order_by(AccountStatusChange.changed_at.desc())
        .limit(limit)
    )
    for change in statuses:
        entry = HistoryEntry(
            occurred_at=change.changed_at,
            actor=None,
            kind="status",
            changes={"account_status": {"from": change.from_status, "to": change.to_status}},
            reason=change.reason,
        )
        entries.append((entry, change.changed_by_id))

    actor_ids = {actor_id for _, actor_id in entries if actor_id}
    names = {}
    if actor_ids:
        names = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(actor_ids)))}
    resolved = [
        entry.model_copy(update={"actor": _person(names.get(actor_id))}) for entry, actor_id in entries
    ]
    return sorted(resolved, key=lambda e: e.occurred_at, reverse=True)[:limit]


@dataclass(frozen=True)
class NewAccount:
    name: str
    domain: str
    source: str
    facts: dict[str, Any]


async def create_accounts(
    session: AsyncSession, actor: Actor, new_accounts: list[NewAccount], *, batch_label: str, qualified: bool = False
) -> list[uuid.UUID]:
    """Create accounts in one sourcing batch, skipping domains that already exist. Unless they come with a verdict (Sales Sourcing), they need one first (spec 51)."""
    existing = await repo.find_by_domains(session, [a.domain for a in new_accounts])
    unique: dict[str, NewAccount] = {}
    for a in new_accounts:
        unique.setdefault(a.domain.strip().lower(), a)
    # A deleted account's domain gets a new account beside it; the deleted one stays deleted (accounts/held_domains.py).
    fresh = [a for domain, a in unique.items() if domain and domain not in existing]
    if not fresh:
        return []
    await bind_actor(session, actor.user_id)
    now = utc_now_naive()
    batch = SourcingBatch(
        filename=batch_label, status="completed", total_rows=len(fresh), processed_rows=len(fresh), created_companies=len(fresh), meta={"source": "prospecting"},
        created_by_id=actor.user_id, created_by_name=actor.name, created_by_email=actor.email, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(batch)
    await session.flush()
    created: list[uuid.UUID] = []
    for new in fresh:
        domain = new.domain.strip().lower()
        account = AccountRecord(
            id=uuid.uuid4(), name=new.name, domain=domain, sourcing_batch_id=batch.id, created_by_id=actor.user_id, created_by_name=actor.name,
            enrichment_sources={new.source: new.facts}, events=[], use_case=[], created_at=now, updated_at=now, icp_check=None if qualified else icp_verdict.NEEDED,
        )  # fmt: skip
        if await held_domains.inserted(session, account):
            created.append(account.id)
    await session.commit()
    return created


async def existing_by_domain(session: AsyncSession, domains: list[str]) -> dict[str, uuid.UUID]:
    return await repo.find_by_domains(session, domains)


# Fields enrichment may fill. It never overwrites a manual edit or a value it
# didn't set itself (imported or legacy data); it only fills blanks or
# refreshes what an enrichment source wrote before.
ENRICHABLE = ("industry", "employee_count", "headquarters", "description", "funding_stage", "tech_stack")
ENRICHMENT_SOURCES = frozenset({"apollo", "crustdata", "demo", "hunter", "builtwith"})


async def apply_enrichment(
    session: AsyncSession, account_id: uuid.UUID, facts: dict[str, Any], *, source: str, raw: dict[str, Any]
) -> list[str]:
    account = await session.get(AccountRecord, account_id, with_for_update=True, populate_existing=True)
    if account is None or account.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    marks = provenance_of(account)
    updated = []
    for field_name in ENRICHABLE:
        value = facts.get(field_name)
        current = getattr(account, field_name)
        if value in (None, "", [], ()):
            continue
        mark = marks.get(field_name)
        if current not in (None, "", [], {}) and (mark is None or mark.source not in ENRICHMENT_SOURCES):
            continue
        if current != value:
            setattr(account, field_name, value)
            updated.append(field_name)
    now = utc_now_naive()
    sources = dict(account.enrichment_sources or {})
    sources[source] = {**raw, "fetched_at": now.isoformat() + "Z"}
    account.enrichment_sources = sources
    mark_provenance(account, updated, source)
    rescore(account)
    account.enriched_at = now
    account.updated_at = now
    return updated


def rescore(account: AccountRecord) -> None:
    """Recompute the ICP fit the way the legacy scorer does, import profile included."""
    sources = account.enrichment_sources if isinstance(account.enrichment_sources, dict) else {}
    account.icp_score, account.icp_tier = score(
        Firmographics(
            employee_count=account.employee_count,
            funding_stage=account.funding_stage,
            industry=account.industry,
            vertical=account.vertical,
            has_dap=account.has_dap,
            technologies=tuple(_technologies(account.tech_stack)),
            arr_estimate=float(account.arr_estimate) if account.arr_estimate is not None else None,
        ),
        sources.get("import"),
    )
