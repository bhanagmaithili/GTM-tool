"""The migration's jobs, in the order they run (spec 31.2)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

NOT_STARTED = "not_started"
DRY_RUN_DONE = "dry_run_done"
RUNNING = "running"
PAUSED_BUDGET = "paused_budget"
STOPPED = "stopped"
DONE = "done"

M0, M1, M2, M2B, M3, M4, M5, M6, M7, M8, M9, M10 = "M0", "M1", "M2", "M2b", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10"
INTENT, RESOURCING, PROSPECTING = "intent", "resourcing", "prospecting"
# One account per run: a Studio run only posts its result at the very end, so a crash partway through a batch lost every account already finished (spec 31.9 asked for 10).
PROSPECT_BATCH = 1
MAX_RUNS_AT_ONCE = 3
# Inside Studio's 15, leaving room for scheduled runs and what people start by hand.
PROSPECT_RUNS_AT_ONCE = 9
INTENT_RUNS_AT_ONCE = 4


_PACIFIC = ZoneInfo("America/Los_Angeles")


def _pacific(*when: int) -> datetime:
    return datetime(*when, tzinfo=_PACIFIC).astimezone(UTC).replace(tzinfo=None)


# M2 closes on Sunday noon (spec 31.4). The dedupe waits for the folder to be imported or an admin to say the sheets are in, and no longer than that, so it counts what's imported and nothing merges just because M0 was confirmed. A rep's accounts only wait if Rakesh holds them (spec 31.17).
SHEETS_LAST = _pacific(2026, 11, 1, 12)
SHEETS_DUE = SHEETS_LAST
# Monday's drafts start by Sunday night, whatever hasn't finished by then (spec 31.2). This has to come before the nightly batch at 17:00 PT, or a first draft is only written when it falls due at 08:00 in the contact's zone, which for Mountain and Pacific is after Monday's 06:00 PT go-live.
DRAFTS_AT = _pacific(2026, 11, 1, 16, 30)


@dataclass(frozen=True)
class JobInfo:
    key: str
    label: str
    what: str
    needs: tuple[str, ...]
    # Runs in Agent Studio, so it waits for its start button (spec 31.16).
    studio: bool = False


JOBS: tuple[JobInfo, ...] = (
    JobInfo(M0, "Snapshot", "The database snapshot, and how many companies, contacts, deals and activities there are.", ()),
    JobInfo(M1, "Settings", "Silent mode, credit guards, the suppression list and this page.", (M0,)),
    JobInfo(M2, "Rep sheets", "The sheets reps have already prospected.", (M1,)),
    JobInfo(M2B, "Existing data", "Rakesh's folder of active deals, prospects, contacts and enrichment.", (M1,)),
    JobInfo(M3, "Contact dedupe", "One record per person, across the CRM, Instantly, Gmail, calls and sheets.", (M2,)),
    JobInfo(M4, "Campaign history", "Instantly and Gmail history, bounces, opt-outs and cool-downs.", (M3,)),
    JobInfo(M5, "Prospecting eligibility", "Which accounts prospecting runs for, and what it does on each.", (M4,)),
    JobInfo(M6, "Intent baselines", "Agency triage and baseline checks, silent.", (M1,), studio=True),
    JobInfo(M7, "Prospecting runs", "Finds what's missing on eligible accounts.", (M2B, M5), studio=True),
    JobInfo(M8, "Unknown domains", "Finds the real domain for companies that don't have one, ten at a time.", (M1,), studio=True),
    JobInfo(M9, "LinkedIn mapping", "Each rep's existing connections, from HeyReach.", (M1,)),
    JobInfo(M10, "Monday's drafts", "Campaign drafts waiting for each rep's approval.", (M4, M7)),
)
BY_KEY = {job.key: job for job in JOBS}
# Who the three start buttons are for (spec 31.16).
STUDIO_STARTERS = frozenset({"rakesh@beacon.li"})
