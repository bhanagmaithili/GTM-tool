"""Prospecting several accounts in one workflow run (spec 31.7): the migration's ten at a time. Each account is taken in as a single run's would be."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.enrichment import hooks as enrichment_hooks
from gtm.modules.enrichment import in_flight, providers
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import payload, results
from gtm.modules.prospect_runs.vocabulary import MIN_READY, SLOT, TARGET_COUNT
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

BATCH = "batch"
ENRICH = "enrich"
LARGE_TARGET = 12
LARGE_ACCOUNT = 1000


def _missing(contact: dict[str, Any], phones: bool = True, serve: dict[str, bool] | None = None, phone_listed: bool = False) -> list[str]:
    """What may be looked up for someone: an email for anyone, a mobile only for Director and above. A field that's filled never is (spec 31.17).

    ``serve`` says which fields MoltSets can take right now (providers.availability). One it can't isn't asked of Studio, so a shortage can't fail the run, and Apollo fills it.
    """
    from gtm.modules.meetings.levels import seniority

    found = []
    if (not (contact.get("email") or "").strip() or contact.get("email_status") == "bounced") and (serve or {}).get("email", True):
        found.append("email")
    # A phone is for Director and above, unless this person was named for one by the list the run was made from (``phone_listed``, set only by the listed-enrichment tool).
    if phones and not (contact.get("phone") or "").strip() and (seniority(contact.get("title")) or phone_listed) and (serve or {}).get("phone", True):
        found.append("phone")
    if not (contact.get("linkedin_url") or "").strip() and (serve or {}).get("linkedin_url", True):
        found.append("linkedin_url")
    return found


def is_batch(run: StudioRunRecord) -> bool:
    return (run.request or {}).get("mode") == BATCH


def lookups_without_phones(contact: Any) -> list[str]:
    """What a bulk fix would look up for this person. Phone tokens are too few to spend in bulk."""
    return _missing({"email": contact.email, "email_status": contact.email_status, "linkedin_url": contact.linkedin_url}, phones=False)


def queue(session: AsyncSession, slot: StudioJobSlotRecord, accounts: list[tuple[uuid.UUID, str]], now: datetime, *, job: str, limits: dict[str, Any] | None = None, only_contacts: list[str] | None = None, started_by: uuid.UUID | None = None, wanted: dict[str, list[str]] | None = None, phone_listed: list[str] | None = None, no_studio_phone: list[str] | None = None, extra: dict[str, Any] | None = None) -> StudioRunRecord:
    request = {"mode": BATCH, "migration_job": job, "accounts": [{"company_id": str(company_id), "mode": mode} for company_id, mode in accounts], "company_ids": [str(company_id) for company_id, _ in accounts], "limits": limits or {}, **({"only_contacts": only_contacts} if only_contacts else {}), **({"wanted": wanted, "with_phones": True} if wanted else {}), **({"phone_listed": phone_listed} if phone_listed else {}), **({"no_studio_phone": no_studio_phone} if no_studio_phone else {}), **(extra or {})}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[], request=request)
    session.add(run)
    return run


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    from gtm.modules.meetings.levels import seniority

    request = run.request or {}
    accounts = []
    kept = []
    asked_contacts: list[str] = []
    directors = 0
    only = request.get("only_contacts")
    serve = await providers.availability(session, now)
    if serve["phone"] and not await in_flight.phones_have_room(session, run, SLOT, now):
        serve = {**serve, "phone": False}
    for item in request.get("accounts", []):
        company = await session.get(AccountRecord, uuid.UUID(str(item["company_id"])))
        if company is None or company.deleted_at is not None:
            continue
        found = await payload.account_payload(session, company, item["mode"], None, now, serve=serve)
        found["target_count"] = LARGE_TARGET if (company.employee_count or 0) >= LARGE_ACCOUNT else TARGET_COUNT
        if item["mode"] == ENRICH:
            # With contacts listed, Studio skips the search and only looks up what's missing (spec 29.1, 31.17). A fill searches, skipping existing_contacts.
            # A listed run names what each person needs (the fields their next campaign step uses): only those are asked of Studio, and a phone only for Director and above.
            wanted = request.get("wanted") or {}
            listed_phone = set(request.get("phone_listed") or [])
            no_phone = set(request.get("no_studio_phone") or [])  # MoltSets has only so many phone tokens above the floor: these people's phones are left to Apollo
            found["contacts"] = [
                {**contact, "missing": missing} for contact in found["existing_contacts"]
                if (only is None or contact["contact_id"] in only)
                and (missing := [field for field in _missing(contact, phones=only is None or bool(wanted), serve=serve, phone_listed=contact["contact_id"] in listed_phone) if (not wanted or field in wanted.get(contact["contact_id"], [])) and not (field == "phone" and contact["contact_id"] in no_phone)])
            ]  # fmt: skip
            if not found["contacts"]:
                # Nobody left to look up here (or MoltSets can't serve what's missing), and an empty list would have Studio search the account instead.
                continue
        asked_contacts.extend(contact["contact_id"] for contact in found.get("contacts", []))
        directors += sum(1 for contact in found["existing_contacts"] if seniority(contact.get("title")))
        accounts.append(found)
        kept.append(item)
        company.prospect_state, company.prospect_error = "finding", None
    if not accounts:
        raise StudioError("Every account in that batch was deleted before prospecting started.")
    run.counts = {**(run.counts or {}), "directors_sent": directors, "asked_contacts": asked_contacts, "moltsets_unavailable": sorted(field for field, ok in serve.items() if not ok)}
    if only is not None:
        run.request = {**request, "accounts": kept, "company_ids": [item["company_id"] for item in kept]}
    return {"mode": BATCH, "accounts": accounts, "target_count": TARGET_COUNT, "min_count": MIN_READY, "limits": request.get("limits") or {}, "skip_phone_lookup": not serve["phone"]}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Each account's result goes in on its own. One that comes back with nothing, or an error, is failed, and the rest still count."""
    request = run.request or {}
    wanted = {str(item["company_id"]) for item in request.get("accounts", [])}
    done: list[str] = []
    failed: dict[str, str] = {}
    usage: dict[str, Any] = {}
    totals = {"created": 0, "updated": 0, "kept": 0, "to_review": 0, "suppressed": 0, "elsewhere": 0, "left_company": 0, "conflicts": 0, "thin": 0}
    if output and run.ingested_at is None:
        raw = output.get("accounts")
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or str(item.get("company_id")) not in wanted or str(item.get("company_id")) in done:
                continue
            company_id = str(item["company_id"])
            company = await session.get(AccountRecord, uuid.UUID(company_id))
            if company is None:
                failed[company_id] = "That company has gone."
                continue
            if isinstance(item.get("usage"), dict):
                usage[company_id] = item["usage"]
            if item.get("error"):
                company.prospect_state, company.prospect_error = "failed", str(item["error"])[:500]
                failed[company_id] = str(item["error"])[:500]
                continue
            tally = await results.apply(session, run, company, item, now)
            for name in totals:
                totals[name] += getattr(tally, name, 0)
            run.skipped = [*(run.skipped or []), *tally.skipped]
            await results.settle(session, run, company, item, now, tell=False)
            totals["thin"] += bool((run.counts or {}).get("thin"))
            done.append(company_id)
        run.ingested_at = now
    for company_id in wanted - set(done) - set(failed):
        failed[company_id] = error or "Studio's result didn't include this account."
        company = await session.get(AccountRecord, uuid.UUID(company_id))
        if company is not None:
            company.prospect_state, company.prospect_error = "failed", failed[company_id][:500]
    run.counts = {**(run.counts or {}), **totals, "partial": partial, "accounts_done": done, "accounts_failed": failed, "account_usage": usage, "duration_sec": int((now - run.started_at).total_seconds()) if run.started_at else None}
    run.status, run.ended_at, run.error = status, now, error
    await enrichment_hooks.after_run(session, run, now)


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    """A batch that ended without reaching ``finish``."""
    for item in (run.request or {}).get("accounts", []):
        company = await session.get(AccountRecord, uuid.UUID(str(item["company_id"])))
        if company is not None:
            company.prospect_state, company.prospect_error = "failed", run.error
