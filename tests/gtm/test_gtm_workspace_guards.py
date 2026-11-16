"""Marketing workspace W2d: two ratchets that keep the third workspace from being forgotten.

1. A writer of a workspace-carrying row names its workspace (audit test 12). Building one of the classes below with no
   ``workspace=`` silently makes it a Sales row (or, for the required columns, fails late), so a new site must say which.
2. Nobody adds a new ``== PARTNER`` / ``!= PARTNER`` test (audit test 13). With three workspaces, "not Partnerships" is not
   "Sales": a new branch must go through the registry (``workspace.WORKSPACES``, ``workspace.LABELS``, a per-workspace table).

Both are counted per file against what exists today. Fixing a site lowers its count; the test then asks you to lower the number here,
so the allowance only ever shrinks. Raising it needs a reason in review.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = [p for d in ("gtm", "app") for p in sorted((ROOT / d).rglob("*.py"))]

CARRIERS = {
    "Task", "Meeting", "Notification", "Sequence", "Enrollment", "Deal", "SequenceRecord", "EnrollmentRecord",
    "OutreachDraftRecord", "EngageItemRecord", "DealRecord", "TagRecord", "FaqRecord", "FaqSuggestionRecord", "IntentWatchRecord", "EventRecord",
}
UNNAMED_WRITERS = {
    "app/api/v1/endpoints/notifications.py:Deal": 1,
    "app/services/personal_email_sync.py:Meeting": 1,
    "app/services/system_task_store.py:Task": 1,
    "app/services/tldv_sync.py:Meeting": 1,
    "app/services/zippy_actions.py:Task": 1,
    "app/tasks/alert_rules.py:Task": 1,
    "gtm/modules/dealcycle/meetings.py:DealRecord": 2,
    "gtm/modules/events/service.py:EventRecord": 1,
    "gtm/modules/intent/schedule.py:IntentWatchRecord": 1,
    "gtm/modules/myday/sources.py:Meeting": 1,
    "gtm/modules/sequences/manage.py:SequenceRecord": 1,
    "gtm/modules/sequences/service.py:SequenceRecord": 1,
}

PARTNER_TESTS = {
    "app/services/deal_stages.py": 2,
    "app/services/reply_alerts.py": 1,
    "app/services/sdr_reassignment.py": 1,
    "gtm/modules/accounts/motion.py": 1,
    "gtm/modules/accounts/partner_only.py": 6,
    "gtm/modules/accounts/touch_owners.py": 2,
    "gtm/modules/admin/pipeline.py": 1,
    "gtm/modules/analytics/partner_close_date.py": 1,
    "gtm/modules/analytics/partner_funnel.py": 6,
    "gtm/modules/analytics/partner_mine.py": 7,
    "gtm/modules/analytics/partners_view.py": 4,
    "gtm/modules/analytics/workspace_tables.py": 4,
    "gtm/modules/assistant/plan_reads.py": 1,
    "gtm/modules/assistant/prompt.py": 1,
    "gtm/modules/dealcycle/meetings.py": 5,
    "gtm/modules/dealcycle/payload.py": 2,
    "gtm/modules/dealcycle/vocabulary.py": 1,
    "gtm/modules/marketing_abm/service.py": 1,
    "gtm/modules/deals/owners.py": 1,
    "gtm/modules/deals/partner_filters.py": 1,
    "gtm/modules/deals/partner_stages.py": 1,
    "gtm/modules/deals/stages.py": 1,
    "gtm/modules/events/during_api.py": 1,
    "gtm/modules/intake/sequence_start.py": 2,
    "gtm/modules/intake/side.py": 1,
    "gtm/modules/intent/marketing.py": 1,
    "gtm/modules/intent/partner_watch.py": 3,
    "gtm/modules/intent/results.py": 1,
    "gtm/modules/intent/schedule.py": 2,
    "gtm/modules/intent/watchlist.py": 3,
    "gtm/modules/library/service.py": 1,
    "gtm/modules/linkedin_watch/salesnav_items.py": 1,
    "gtm/modules/myday/no_campaign.py": 1,
    "gtm/modules/myday/ownership.py": 2,
    "gtm/modules/myday/sources.py": 1,
    "gtm/modules/notifications/audience.py": 1,
    "gtm/modules/notifications/events.py": 3,
    "gtm/modules/notifications/schedule.py": 1,
    "gtm/modules/notifications/service.py": 1,
    "gtm/modules/outreach/campaign.py": 1,
    "gtm/modules/outreach/drafter.py": 2,
    "gtm/modules/outreach/fit_hold.py": 3,
    "gtm/modules/outreach/partner_starts.py": 1,
    "gtm/modules/outreach/writing_rules.py": 1,
    "gtm/modules/ownershiphealth/query.py": 4,
    "gtm/modules/partner_accounts/attach.py": 2,
    "gtm/modules/partner_accounts/reads.py": 4,
    "gtm/modules/partner_accounts/routing.py": 1,
    "gtm/modules/partner_accounts/sourcing.py": 1,
    "gtm/modules/partner_accounts/writes.py": 2,
    "gtm/modules/partner_import/plan.py": 2,
    "gtm/modules/plan/partner_target.py": 1,
    "gtm/modules/prospect_runs/queueing.py": 3,
    "gtm/modules/prospect_runs/re_enrich.py": 1,
    "gtm/modules/prospects/repo.py": 5,
    "gtm/modules/sequences/owners.py": 2,
    "gtm/modules/sequences/preview.py": 1,
    "gtm/modules/sequences/rules.py": 5,
    "gtm/modules/sourcing/backlog.py": 9,
    "gtm/modules/sourcing/models.py": 1,
    "gtm/modules/sourcing/move_sides.py": 5,
    "gtm/modules/sourcing/queue.py": 2,
    "gtm/modules/sourcing/rework.py": 2,
    "gtm/modules/sourcing/vocabulary.py": 1,
    "gtm/modules/watchtower/accounts_match.py": 1,
    "gtm/modules/watchtower/nudges.py": 3,
    "gtm/modules/watchtower/triage.py": 2,
    "gtm/tools/apply_partner_import.py": 3,
    "gtm/tools/apply_verdict_sheet.py": 4,
    "gtm/tools/backfill_account_motion.py": 1,
    "gtm/tools/enrich_listed_contacts.py": 1,
    "gtm/tools/move_deals_to_partners.py": 1,
    "gtm/tools/reassign_owner.py": 2,
    "gtm/tools/send_to_older_review.py": 1,
}
_TEST = re.compile(r"(?:==|!=) *(?:workspace\.)?PARTNER\b|(?:==|!=) *\"partner\"")


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def _unnamed() -> Counter:
    found: Counter = Counter()
    for path in CODE:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CARRIERS:
                if "workspace" not in {k.arg for k in node.keywords} and None not in {k.arg for k in node.keywords}:
                    found[f"{_rel(path)}:{node.func.id}"] += 1
    return found


def _partner_tests() -> Counter:
    return Counter({_rel(p): n for p in CODE if (n := len(_TEST.findall(p.read_text())))})


def _ratchet(now: Counter, allowed: dict[str, int], what: str) -> None:
    grew = {k: (allowed.get(k, 0), n) for k, n in now.items() if n > allowed.get(k, 0)}
    assert not grew, f"New {what} (was, now): {grew}. Name the workspace, or use the registry."
    shrunk = {k: (n, now.get(k, 0)) for k, n in allowed.items() if now.get(k, 0) < n}
    assert not shrunk, f"Fewer {what} than allowed (was, now): {shrunk}. Lower the numbers in this file."


def test_every_new_writer_of_a_workspace_row_names_its_workspace():
    _ratchet(_unnamed(), UNNAMED_WRITERS, "writers with no workspace=")


def test_nobody_adds_a_partner_or_not_partner_test_outside_the_ones_that_exist():
    _ratchet(_partner_tests(), PARTNER_TESTS, "PARTNER comparisons")

