"""Enrich a list of people in batches: MoltSets first (a Studio run), then Apollo for what is still blank. Shows the plan unless told to apply.

Why: Rakesh, 10 Nov: "run for the 174", the people in a campaign whose next step needs a phone or a LinkedIn address they don't have
(/data/handover/prospects-to-enrich-2026-11-10.xlsx, Main list, bucket "Stuck now"). It uses the same pieces as everything else: a Studio
prospecting batch for named contacts (prospect_runs.batches, as the bulk fix does), and the Apollo fill after it (gtm/modules/enrichment),
so the provider order, the identity rules, the spend table and the Apollo switch all apply.

The list: a .xlsx with the "Main list" sheet (its "Stuck now" rows), a .csv with the same headers, or a .txt of contact ids. Each person is asked
for the fields their next campaign step needs ("Needs" column), or every blank one for a plain id list: an email if it is blank, a LinkedIn
address if blank, a phone only for Director and above. Someone whose step needs a phone but is below Director is listed as "not asked", unless --phone-for-listed is given: then a person this list says needs a phone is asked for one
whether or not they are Director and above (Rakesh, 10 Nov, "enrich them"), MoltSets first then Apollo, the dry run shows them with the reason "listed by Rakesh", and the runs are marked so no other run gets it.

--apply needs: the Apollo switch ON (Settings > Agents & Workflows > Contact data providers), a Studio prospecting slot that is ready, and
--started-by EMAIL (the person the runs are credited to). It queues one Studio run per --batch people (default 25), waits for it to end and
for Apollo's fill to finish, journals the result, and goes on to the next. It starts a batch only if MoltSets' hourly record limit has room
for it and the Apollo credit estimate (what the batches have spent plus the next one's worst case) stays under --ceiling (default 800).
It stops, and says why, on: a Studio run that failed or sent no result, more than 30% of a batch's accounts failing, Apollo errors in a batch
(more than 5, or over 20% of its calls), more than 40% of a batch's Apollo lookups coming back as a different person (mismatch), or no
Studio run reaching an end in 45 minutes.

    python -m gtm.tools.enrich_listed_contacts LIST.xlsx                                   # the plan, changing nothing (the default)
    python -m gtm.tools.enrich_listed_contacts LIST.xlsx --plan-csv plan.csv                # and write it per person
    python -m gtm.tools.enrich_listed_contacts LIST.xlsx --apply --started-by a@b.c --journal j.jsonl --ceiling 800
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.meetings.levels import seniority
from gtm.modules.migration import guards
from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.prospect_runs import batches, queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.db import get_engine, get_session_factory
from gtm.tools.enrich_list_files import NEEDS, Entry, read_list  # noqa: F401  (the tests and callers use them from here)
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

JOB = "listed_enrich"
ASKED_LAST_30 = "Apollo asked in last 30 days"
FIELD_OF = {"phone": "phone", "linkedin": "linkedin_url", "linkedin_url": "linkedin_url", "email": "email"}
PRIOR_FIELDS = ("email", "linkedin_url", "phone", "phone_source", "phone_type", "email_verified", "email_status", "phone_status")
RUN_WAIT, FILL_WAIT, POLL = timedelta(minutes=45), timedelta(minutes=30), 30


@dataclass
class Row:
    entry: Entry
    name: str = ""
    account: str = ""
    title: str = ""
    director: bool = False
    wanted: list[str] = field(default_factory=list)
    studio: list[str] = field(default_factory=list)
    apollo: list[str] = field(default_factory=list)
    credits: int = 0
    records: int = 0
    verdict: str = ""  # asked, not asked, or why not
    company_id: uuid.UUID | None = None
    note: str = ""
    phone_listed: bool = False
    no_studio_phone: bool = False


# --- the plan ---------------------------------------------------------------------------------------------------------------


async def plan(session: Any, entries: list[Entry], now: datetime, *, phone_for_listed: bool = False, phone_budget: int | None = None, apollo_only: bool = False) -> list[Row]:
    """What each person would be asked for, of whom, and the most it could cost. Reads only."""
    settings = await providers.load_settings(session)
    serve = await providers.availability(session, now)
    out = []
    phones_to_studio = 0
    for entry in entries:
        row = Row(entry)
        person = await session.get(ProspectRecord, entry.contact_id)
        if person is None:
            row.verdict = "not found (gone)"
            out.append(row)
            continue
        account = await session.get(AccountRecord, person.company_id) if person.company_id else None
        row.name, row.title, row.account, row.company_id = f"{person.first_name} {person.last_name}".strip(), person.title or "", account.name if account else "", person.company_id
        row.director = bool(seniority(person.title))
        if person.do_not_contact or person.prospect_status == "rejected":
            row.verdict = "not asked: do not contact or rejected"
            out.append(row)
            continue
        blank = providers.blank_fields(person, phone=True)
        needed = {FIELD_OF.get(name.lower(), name.lower()) for name in entry.needs} if entry.needs else set(blank)
        row.wanted = sorted(field_ for field_ in needed if field_ in blank)
        if "phone" in row.wanted and not row.director:
            if phone_for_listed and entry.needs and any(FIELD_OF.get(name.lower(), name.lower()) == "phone" for name in entry.needs):
                # Only for a person this list says needs a phone for their call step, and only with the option: Rakesh, 10 Nov.
                row.phone_listed, row.note = True, "listed by Rakesh: a phone is asked although below Director"
            else:
                row.wanted.remove("phone")
                row.note = "phone needed by the step, but below Director: not asked"
        if entry.needs is not None and "email" in blank and "email" not in row.wanted:
            row.wanted = sorted({*row.wanted, "email"})  # an email is asked whenever it is blank
        if not row.wanted:
            row.verdict = "not asked: " + (row.note or "nothing missing that can be asked")
            out.append(row)
            continue
        row.studio = [field_ for field_ in row.wanted if providers.moltsets_first(settings.order, field_) and serve[field_]]
        if apollo_only:
            row.studio = []  # Studio isn't asked at all (--apollo-only): Apollo has every field alone
        if "phone" in row.studio and phone_budget is not None:
            # MoltSets can serve only as many phones as it has tokens above the floor: the first ones go to it, the rest to Apollo alone.
            if phones_to_studio >= phone_budget:
                row.studio.remove("phone")
            else:
                phones_to_studio += 1
        row.apollo = [field_ for field_ in row.wanted if providers.apollo_may_fill(settings.order, field_)]
        row.no_studio_phone = "phone" in row.wanted and "phone" not in row.studio  # for whatever reason: tokens at the floor, the budget used up, the order: Apollo has it alone
        row.records = len(row.studio)
        row.credits = sum(providers.CREDITS[field_] for field_ in row.apollo)
        row.verdict = "asked"
        out.append(row)
    return out


async def phone_budget(session: Any, now: datetime) -> int | None:
    """How many more phones MoltSets can be asked for: its tokens above the floor, by the same count the Contact data providers card goes by. None when the count is unknown (too old to trust), which means it is asked."""
    tokens = await providers.phone_tokens(session, now)
    floor = (await providers.load_settings(session)).phone_token_floor
    return None if tokens.value is None else max(0, tokens.value - floor)


async def availability_lines(session: Any, now: datetime) -> list[str]:
    """Exactly what decides whether Studio is asked, as the card shows it, so the plan and the card can be compared line by line."""
    settings = await providers.load_settings(session)
    tokens = await providers.phone_tokens(session, now)
    serve = await providers.availability(session, now)
    used = await guards.records_since(session, now - timedelta(hours=1))
    blocked = {name: until for name, until in settings.blocked.items() if name in providers.FIELDS}
    return [
        f"MoltSets phone tokens: {tokens.value if tokens.value is not None else 'unknown'} (last count {tokens.last}, {tokens.source or 'none'}, at {tokens.at} UTC, {'too old to go by' if tokens.stale else 'current'}); floor {settings.phone_token_floor}; trusted for {settings.tokens_stale_hours} h.",
        f"MoltSets records in the last hour: {used} of {settings.records_per_hour}. Switched off after an error: {blocked or 'nothing'}. Provider order: {settings.order}.",
        f"Studio is asked for: {', '.join(name for name in providers.FIELDS if serve[name]) or 'nothing'} (the card's \"serving\"). Phone budget for MoltSets: {await phone_budget(session, now)}. Apollo switch: {'ON' if settings.apollo_fill_on else 'OFF'}.",
    ]


def chunks(rows: list[Row], size: int) -> list[list[Row]]:
    """The people to ask, grouped by account and cut into batches of about ``size``."""
    asked = sorted((row for row in rows if row.verdict == "asked"), key=lambda row: (str(row.company_id), row.name))
    return [asked[start : start + size] for start in range(0, len(asked), size)]


def summary(rows: list[Row], size: int, settings: Any) -> list[str]:
    asked = [row for row in rows if row.verdict == "asked"]
    batches_ = chunks(rows, size)
    records = sum(row.records for row in asked)
    return [
        f"{len(rows)} people in the list; {len(asked)} would be asked, {len(rows) - len(asked)} not.",
        f"Studio (MoltSets): up to {records} records in {len(batches_)} batches of {size}; the hourly limit is {settings.records_per_hour}, so about {max(1, round(records / max(1, settings.records_per_hour) * 60))} minutes of limit.",
        f"Apollo: worst case {sum(row.credits for row in asked)} credits (1 an email, 5 a phone, LinkedIn 0), only for what Studio leaves blank and only after the identity check.",
        "By field asked: " + ", ".join(f"{name} {sum(1 for row in asked if name in row.wanted)}" for name in ("phone", "linkedin_url", "email")),
        _below_line(rows),
        f"Phones: {sum(1 for row in asked if 'phone' in row.studio)} go to MoltSets first and {sum(1 for row in asked if 'phone' in row.wanted and 'phone' not in row.studio)} to Apollo alone (MoltSets tokens above the floor, or not served right now); Apollo covers whatever MoltSets leaves blank, so its worst case is for every phone.",
        f"Phone below Director, listed by Rakesh (--phone-for-listed): {sum(1 for row in asked if row.phone_listed)} people, worst case {sum(providers.CREDITS['phone'] for row in asked if row.phone_listed)} Apollo credits (included above).",
        "Not asked: " + (", ".join(f"{count} {why}" for why, count in _counts(row.verdict for row in rows if row.verdict != "asked").items()) or "nobody"),
    ]


def _below_line(rows: list[Row]) -> str:
    left = sum(1 for row in rows if row.note.startswith("phone needed by the step"))
    if not left:
        return "Phone steps below Director: none are left out."
    return f"Phone steps below Director and above, NOT asked: {left} people. They stay without a phone and their call step is untouched until Rakesh decides (a rep's Re-enrich click does ask); --phone-for-listed asks for them."


def _counts(values: Any) -> dict[str, int]:
    found: dict[str, int] = {}
    for value in values:
        found[value] = found.get(value, 0) + 1
    return found


def write_plan(rows: list[Row], path: str) -> None:
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["contact_id", "name", "title", "account", "director_or_above", "step_needs", "wanted", "asked_of_studio", "apollo_may_fill", "worst_case_apollo_credits", "studio_records", "verdict", "phone_listed", "phone_to_apollo_alone", "note"])
        for row in rows:
            out.writerow([row.entry.contact_id, row.name, row.title, row.account, int(row.director), " ".join(row.entry.needs or []), " ".join(row.wanted), " ".join(row.studio), " ".join(row.apollo), row.credits, row.records, row.verdict, int(row.phone_listed), int(row.no_studio_phone), row.note])


# --- running it -------------------------------------------------------------------------------------------------------------


def _journal(path: str | None, entry: dict[str, Any]) -> None:
    line = json.dumps({"at": utc_now_naive().isoformat() + "Z", **entry}, default=str)
    print(line)
    if path:
        with open(path, "a") as handle:
            handle.write(line + "\n")


async def _spent(session: Any, ids: list[uuid.UUID], since: datetime) -> int:
    return int(await session.scalar(select(func.coalesce(func.sum(ProviderCallRecord.credits), 0)).where(ProviderCallRecord.contact_id.in_(ids), ProviderCallRecord.at >= since, ProviderCallRecord.provider == "apollo")) or 0)


async def _after(session: Any, run_id: uuid.UUID, ids: list[uuid.UUID], since: datetime) -> dict[str, Any]:
    run = await session.get(StudioRunRecord, run_id, populate_existing=True)
    if run is None:  # a batch with nothing for Studio: only Apollo's calls count
        run = StudioRunRecord(id=run_id, status="succeeded", counts={}, usage={})
    calls = (await session.scalars(select(ProviderCallRecord).where(ProviderCallRecord.contact_id.in_(ids), ProviderCallRecord.at >= since))).all()
    counts = run.counts or {}
    return {
        "run": str(run_id), "status": run.status, "error": run.error, "accounts_failed": counts.get("accounts_failed") or {}, "usage": run.usage or {}, "fallback": (counts.get("apollo_fallback") or {}).get("state"),
        "apollo_calls": len(calls), "apollo_credits": sum(call.credits for call in calls), "outcomes": _counts(f"{call.field}:{call.outcome}" for call in calls),
        "errors": sum(1 for call in calls if call.outcome in ("error", "out_of_credits")), "mismatches": sum(1 for call in calls if call.outcome == "mismatch"),
    }  # fmt: skip


def stop_reason(done: dict[str, Any], accounts_in_batch: int) -> str | None:
    if done["status"] != "succeeded":
        return f"the Studio run ended {done['status']}: {done['error'] or 'no reason given'}"
    if accounts_in_batch and len(done["accounts_failed"]) / accounts_in_batch > 0.30:
        return f"{len(done['accounts_failed'])} of {accounts_in_batch} accounts failed"
    calls = done["apollo_calls"]
    if done["errors"] > 5 or (calls and done["errors"] / calls > 0.20):
        return f"Apollo returned errors on {done['errors']} of {calls} lookups"
    if calls >= 5 and done["mismatches"] / calls > 0.40:
        return f"{done['mismatches']} of {calls} Apollo lookups came back as a different person"
    return None


async def _ask_apollo_directly(rows: list[Row], user_id: uuid.UUID, number: int, journal: str | None) -> None:
    """Apollo for the people nothing could be asked of MoltSets for: the same fill, the same identity check and spend rows, one person at a time."""
    for row in rows:
        async with get_session_factory()() as session:
            changed = await providers.apollo_fill(session, row.entry.contact_id, set(row.apollo), utc_now_naive(), by=user_id, reason="MoltSets can't serve it right now; listed by Rakesh", rest=False)
            await session.commit()
        _journal(journal, {"event": "apollo direct", "batch": number, "contact": str(row.entry.contact_id), "asked": sorted(row.apollo), "written": sorted(changed)})
        await asyncio.sleep(0.5)


async def apply(path: str, *, size: int, ceiling: int, started_by: str, journal: str | None, phone_for_listed: bool = False, apollo_only: bool = False) -> int:
    entries = read_list(path)
    async with get_session_factory()() as session:
        user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == started_by.lower()))
        if user is None:
            raise SystemExit(f"No user with the email {started_by}.")
        settings = await providers.load_settings(session)
        if not settings.apollo_fill_on:
            raise SystemExit("The Apollo switch is off: turn on 'Apollo fills after Studio runs' on the Contact data providers card first.")
        slot = await queueing.usable_slot(session)
        if slot is None and not apollo_only:
            raise SystemExit("The prospecting slot isn't ready (switched off or no webhook).")
        rows = await plan(session, entries, utc_now_naive(), phone_for_listed=phone_for_listed, phone_budget=await phone_budget(session, utc_now_naive()), apollo_only=apollo_only)
        todo = chunks(rows, size)
        _journal(journal, {"event": "availability", "lines": await availability_lines(session, utc_now_naive())})
        _journal(journal, {"event": "start", "list": path, "people": len(entries), "batches": len(todo), "ceiling": ceiling, "by": started_by, "phone_for_listed": phone_for_listed, "apollo_only": apollo_only})
        started = utc_now_naive()
        everyone = [row.entry.contact_id for row in rows]
        state = await session.get(MigrationSettingsRecord, 1)
        budgets = guards.budgets_of(state) if state is not None else guards.DEFAULT_BUDGETS
    for number, batch in enumerate(todo, 1):
        waited = utc_now_naive()
        while True:  # the hourly limit: wait until this batch's worst case fits
            async with get_session_factory()() as session:
                settings = await providers.load_settings(session)
                used = await guards.records_since(session, utc_now_naive() - timedelta(hours=1))
                spent = await _spent(session, everyone, started)
            if used + sum(row.records for row in batch) <= settings.records_per_hour:
                break
            if utc_now_naive() - waited > timedelta(hours=3):
                _journal(journal, {"event": "stopped", "batch": number, "why": "MoltSets' hourly limit did not clear in 3 hours"})
                return 1
            _journal(journal, {"event": "waiting", "batch": number, "why": f"{used} records in the last hour, limit {settings.records_per_hour}"})
            await asyncio.sleep(300)
        worst = sum(row.credits for row in batch)
        if spent + worst > ceiling:
            _journal(journal, {"event": "stopped", "batch": number, "why": f"Apollo estimate would pass the ceiling: {spent} spent + {worst} worst case > {ceiling}"})
            return 0
        # The snapshot is old: look at each person again now, and ask only those who still need something.
        async with get_session_factory()() as session:
            # MoltSets' phone tokens are counted again before every batch (the last batch's run reported its count): phones go to it while tokens stay above the floor, and to Apollo alone after.
            again = await plan(session, [row.entry for row in batch], utc_now_naive(), phone_for_listed=phone_for_listed, phone_budget=await phone_budget(session, utc_now_naive()), apollo_only=apollo_only)
            batch = [row for row in again if row.verdict == "asked"]
            if not batch:
                _journal(journal, {"event": "skipped", "batch": number, "why": "everyone in it was filled or changed since the snapshot"})
                continue
            prior = {}
            for row in batch:
                person = await session.get(ProspectRecord, row.entry.contact_id)
                prior[str(row.entry.contact_id)] = {name: getattr(person, name) for name in PRIOR_FIELDS} | {"wanted": row.wanted}
        _journal(journal, {"event": "prior", "batch": number, "contacts": prior})  # what the undo tool puts back
        # People with something MoltSets can be asked for go in a Studio run. People with nothing for it (a phone-only person while its tokens are at the floor) can't be: Apollo is asked for them directly.
        via, direct = [row for row in batch if row.studio], [row for row in batch if not row.studio]
        ids = [row.entry.contact_id for row in via]
        worst = sum(row.credits for row in batch)
        run_id = None
        accounts: list[Any] = []
        if via:
            async with get_session_factory()() as session:
                now = utc_now_naive()
                accounts = sorted({row.company_id for row in via if row.company_id}, key=str)
                run = batches.queue(
                    session, slot, [(company_id, batches.ENRICH) for company_id in accounts], now, job=JOB, started_by=user.id, only_contacts=[str(i) for i in ids],
                    limits={"exa_per_account": budgets["exa_per_account"], "moltsets_records_per_account": budgets["moltsets_records_per_account_stop"]}, wanted={str(row.entry.contact_id): row.wanted for row in via},
                    phone_listed=[str(row.entry.contact_id) for row in via if row.phone_listed], no_studio_phone=[str(row.entry.contact_id) for row in via if row.no_studio_phone],
                )  # fmt: skip
                run_id = run.id
                await session.commit()
        _journal(journal, {"event": "queued", "batch": number, "run": str(run_id) if run_id else None, "people": len(batch), "to_studio": len(via), "apollo_direct": len(direct), "accounts": len(accounts), "worst_case_credits": worst, "phones_to_studio": sum(1 for row in batch if "phone" in row.studio), "phones_to_apollo_alone": sum(1 for row in batch if row.no_studio_phone)})
        if run_id is not None:
            deadline = utc_now_naive() + RUN_WAIT
            while True:
                await asyncio.sleep(POLL)
                async with get_session_factory()() as session:
                    status = (await session.get(StudioRunRecord, run_id, populate_existing=True)).status
                if status not in ACTIVE_RUN_STATES:
                    break
                if utc_now_naive() > deadline:
                    _journal(journal, {"event": "stopped", "batch": number, "why": "the Studio run did not end in 45 minutes"})
                    return 1
            deadline = utc_now_naive() + FILL_WAIT
            while True:  # Apollo's fill after the run: a few people a minute
                async with get_session_factory()() as session:
                    done = await _after(session, run_id, ids, started)
                if done["fallback"] in (None, "done", "none_needed", "cancelled", "off") or utc_now_naive() > deadline:
                    break
                await asyncio.sleep(POLL)
        else:
            done = {"run": None, "status": "succeeded", "error": None, "accounts_failed": {}, "usage": {}, "fallback": None, "apollo_calls": 0, "apollo_credits": 0, "outcomes": {}, "errors": 0, "mismatches": 0}
        if direct:
            await _ask_apollo_directly(direct, user.id, number, journal)
            async with get_session_factory()() as session:
                every = await _after(session, run_id or uuid.uuid4(), [row.entry.contact_id for row in batch], started)
            done = {**done, "apollo_calls": every["apollo_calls"], "apollo_credits": every["apollo_credits"], "outcomes": every["outcomes"], "errors": every["errors"], "mismatches": every["mismatches"]}
        _journal(journal, {"event": "batch done", "batch": number, **done})
        why = stop_reason(done, len(accounts))
        if why:
            _journal(journal, {"event": "stopped", "batch": number, "why": why})
            return 1
    _journal(journal, {"event": "finished", "batches": len(todo)})
    return 0


async def show(path: str, size: int, plan_csv: str | None, phone_for_listed: bool = False, apollo_only: bool = False) -> None:
    entries = read_list(path)
    async with get_session_factory()() as session:
        now = utc_now_naive()
        rows = await plan(session, entries, now, phone_for_listed=phone_for_listed, phone_budget=await phone_budget(session, now), apollo_only=apollo_only)
        settings = await providers.load_settings(session)
        switch = settings.apollo_fill_on
        header = await availability_lines(session, now)
    print("\n".join(header))
    print("\n".join(summary(rows, size, settings)))
    print(f"Apollo switch: {'ON' if switch else 'OFF (turn it on before --apply)'}")
    if plan_csv:
        write_plan(rows, plan_csv)
        print(f"Per person: {plan_csv}")
    await get_engine().dispose()


async def _apply_and_close(args: Any) -> int:
    code = await apply(args.list, size=args.batch, ceiling=args.ceiling, started_by=args.started_by, journal=args.journal, phone_for_listed=args.phone_for_listed, apollo_only=args.apollo_only)
    await get_engine().dispose()
    return code


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("list")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--batch", type=int, default=25)
    parser.add_argument("--ceiling", type=int, default=800, help="Apollo credits the batches may add up to, as estimated")
    parser.add_argument("--started-by", default="")
    parser.add_argument("--journal", default=None)
    parser.add_argument("--plan-csv", default=None)
    parser.add_argument("--phone-for-listed", action="store_true", help="Ask for a phone for a listed person whose call step needs one even below Director (Rakesh, 10 Nov). Off otherwise; it applies to nothing but this list.")
    parser.add_argument("--apollo-only", action="store_true", help="Don't ask Studio at all (its Enricher is down): Apollo is asked directly for everything it may fill, with the same identity check, spend rows, journal and ceiling.")
    args = parser.parse_args()
    if args.apply:
        if not args.started_by:
            raise SystemExit("--apply needs --started-by EMAIL")
        raise SystemExit(asyncio.run(_apply_and_close(args)))
    asyncio.run(show(args.list, args.batch, args.plan_csv, args.phone_for_listed, args.apollo_only))


if __name__ == "__main__":
    main()
