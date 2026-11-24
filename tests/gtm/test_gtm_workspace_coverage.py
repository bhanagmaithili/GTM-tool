"""Every read of a workspace-scoped table is scoped (spec 46.2).

The workspace listener scopes ORM queries through the models, and a Core read of a scoped table goes through
``workspace.table(...)``, which reads only the current workspace's rows. Neither covers raw SQL, a plain
``table("deals", ...)`` or a mapped model's ``__table__`` used in a Core query. So:

- a plain ``table(...)`` of a scoped table fails, and every module with a Core read of one is listed below, with each
  of its tables checked to read only one workspace;
- every raw SQL statement on a scoped table is listed with why it's right, and a new one fails until it's listed;
- nothing uses a scoped model's ``__table__`` or ``metadata.tables[...]``.
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.sql.expression import TableClause

from gtm.platform import workspace

ROOT = Path(__file__).resolve().parents[2]
NAMES = "|".join(sorted(workspace.SCOPED_TABLES))

# Modules reading a scoped table through Core, each with ``workspace.table(...)``.
CORE_READS = {
    "gtm/modules/accounts/customers.py", "gtm/modules/accounts/engagement.py", "gtm/modules/accounts/export.py", "gtm/modules/accounts/lifecycle.py",
    "gtm/modules/advocacy/permission_tasks.py", "gtm/modules/advocacy/review_ask.py", "gtm/modules/advocacy/roster_import.py", "gtm/modules/alerts/evaluate.py", "gtm/modules/analytics/journey_tables.py", "gtm/modules/analytics/tables.py", "gtm/modules/calls/repo.py",
    "gtm/modules/dealcycle/notes.py", "gtm/modules/deals/stakeholders.py", "gtm/modules/engagement/store.py", "gtm/modules/expansion/service.py", "gtm/modules/inbox/service.py", "gtm/modules/intake/pickup.py", "gtm/modules/mailboxes/privacy.py",
    "gtm/modules/marketing/tables.py", "gtm/modules/marketing_abm/service.py", "gtm/modules/marketing_plan/audits_advocacy.py", "gtm/modules/meetings/records.py", "gtm/modules/meetings/repo.py", "gtm/modules/meetings/work.py",
    "gtm/modules/myday/ownership.py", "gtm/modules/myday/sources.py", "gtm/modules/plan/activity_rows.py", "gtm/modules/plan/ae.py", "gtm/modules/plan/first_meetings.py", "gtm/modules/prospects/lifecycle.py",
    "gtm/modules/reports/calls.py", "gtm/modules/reports/digest.py", "gtm/modules/reports/mail.py", "gtm/modules/reports/pod_report.py",
    "gtm/modules/research/account.py", "gtm/modules/tasks/repo.py", "gtm/modules/timeline/api.py",
    "gtm/platform/account_check.py", "gtm/platform/ownership.py", "gtm/tools/marketing_backlog_dry_run.py",
}  # fmt: skip

# marketing_plan/audits_advocacy.py (R-132): Marketing-only. Its one scoped read, the customers' open deals, runs inside expansion.service._as_sales, so it reads the Sales workspace
# only and never writes; the permission, ask and milestone tables it also reads are Marketing's own global tables, which no workspace scopes.

# advocacy/permission_tasks.py (D37-3): Marketing-only. Its one scoped read, the customers' recent Closed Won deals, runs inside an explicit workspace.scope(SALES) that is put back in a finally; it only raises Marketing tasks.
# advocacy/roster_import.py (D37-2): Marketing-only. Its one scoped read, a customer's closed-won deals (to flag the account owner), runs inside permissions._as_sales, so it reads the Sales
# workspace only and never writes.

# advocacy/review_ask.py (D40-1): Marketing-only. Its one scoped read, a customer's Closed Won deals (the eligible-client rule), runs inside permissions._as_sales, so it reads the Sales
# workspace only and never writes.

# Core reads of a scoped table across both workspaces, on purpose, and why.
BOTH_READS = {
    "gtm/modules/ownershiphealth/query.py": "the daily ownership check reads every open deal, Sales and Partnerships, each against its own side's account owners",
    "gtm/modules/outreach/deal_stage_rule.py": "R1.2 (20 Nov 2026): a deal's stage pauses or ends campaigns at its account in every workspace, as suppression is global (46.4); each stage is matched with its own workspace",
    "gtm/modules/sequences/deal_people.py": "outreach suppression is global (46.4): a deal on hold in either workspace pauses outreach to its account's people in both",
    "gtm/modules/sequences/rules.py": "outreach suppression is global (46.4): a deal in either workspace stops or holds a campaign to its people",
}

# Raw SQL on a scoped table, which no listener rewrites, and why each is right as it is.
RAW_SQL = {
    "gtm/modules/meddpicc/evidence.py": "saves one deal's MEDDPICC read by its id, which is in one workspace",
    "app/api/v1/endpoints/events.py": "renames an event's label on every deal that carries it, in both workspaces",
    "app/services/event_options.py": "renames an event's label on every deal that carries it, in both workspaces",
    "gtm/modules/assistant/knowledge_reads.py": "filters by the request's workspace by hand",
    "gtm/modules/engagement/store.py": "fingerprints only the deal ids its caller already read in its own workspace",
    "gtm/modules/dealalerts/data.py": "reads the Sales workspace's deals by hand (workspace = 'sales') and the rows that hang off them, read-only",
    "gtm/modules/migration/done_means.py": "the go-live migration's one-off check, over every deal",
    "gtm/modules/migration/dedupe.py": "the go-live migration's one-off check: any open deal keeps an account out of prospecting",
    "gtm/modules/migration/eligibility.py": "the go-live migration's one-off check: any deal decides an account's mode",
    "gtm/modules/migration/existing_rows.py": "the go-live migration's import of rep sheets, which are all sales",
    "gtm/modules/migration/older_review.py": "the go-live migration's one-off review list, over every deal",
    "gtm/tools/crustdata_tiers.py": "reads each company's deals on ITS OWN side by hand (d.workspace is 'partner' for a company with a partner row, 'sales' for the rest), read-only, for the Crustdata backfill's plan",
}


# The listener itself, whose docstring names what it rewrites.
LISTENER = "gtm/platform/workspace.py"


def _sources() -> dict[str, str]:
    files = ((str(path.relative_to(ROOT)), path) for folder in ("app", "gtm") for path in (ROOT / folder).rglob("*.py"))
    return {name: path.read_text() for name, path in files if name != LISTENER}


def test_every_core_read_of_a_scoped_table_reads_one_workspace():
    plain = re.compile(rf"""(?<![\w.])table\(\s*["']({NAMES})["']""")
    unscoped = sorted(path for path, source in _sources().items() if plain.search(source))
    assert unscoped == [], "A plain table(...) of a scoped table reads every workspace's rows: use workspace.table(...)."
    scoped = re.compile(rf"""workspace\.table\(\s*["']({NAMES})["']""")
    found = {path for path, source in _sources().items() if scoped.search(source)}
    assert found - CORE_READS == set(), "A new Core read of a scoped table: check it reads the right workspace, then list it here."
    assert CORE_READS - found == set(), "A listed Core read is gone: take it off the list."
    for path in sorted(found):
        module = importlib.import_module(path.removesuffix(".py").replace("/", "."))
        tables = [value for value in vars(module).values() if isinstance(value, TableClause) and value.name in workspace.SCOPED_TABLES]
        assert tables, f"{path} makes its table inside a function, where this test can't check it."
        for core in tables:
            assert isinstance(core, workspace.ScopedTable), f"{path}: {core.name} isn't a workspace.table"
            assert f"{core.name}.workspace = " in str(select(*core.c).compile()), f"{path}: {core.name} reads every workspace"


def test_raw_sql_on_a_scoped_table_is_known():
    pattern = re.compile(rf"\b(FROM|JOIN|UPDATE|INTO)\s+({NAMES})\b")
    found = {path for path, source in _sources().items() if pattern.search(source)}
    assert found - set(RAW_SQL) == set(), "Raw SQL on a scoped table isn't scoped by the listener: filter it by workspace, then list it here."
    assert set(RAW_SQL) - found == set(), "A listed raw SQL read is gone: take it off the list."


def test_no_core_query_uses_a_scoped_model_table():
    pattern = re.compile(rf"""(DealRecord|\bDeal)\.__table__|metadata\.tables\[\s*["']({NAMES})["']|\bTable\(\s*["']({NAMES})["']""")
    found = sorted(path for path, source in _sources().items() if pattern.search(source))
    assert found == [], "A mapped table used in a Core query isn't scoped by the listener: use the model or a lightweight table(...)."


def test_every_read_across_both_workspaces_is_known():
    pattern = re.compile(rf"""workspace\.both_table\(\s*["']({NAMES})["']""")
    found = {path for path, source in _sources().items() if pattern.search(source)}
    assert found == set(BOTH_READS), "A Core read across both workspaces: check it must see both, then list it here with why."


def test_every_model_over_a_carried_table_maps_its_workspace():
    from app.models.meeting import Meeting
    from app.models.notification import Notification
    from app.models.sequence import Enrollment, Sequence
    from app.models.task import Task
    from gtm.modules.linkedin_watch.models import EngageItemRecord
    from gtm.modules.outreach.models import OutreachDraftRecord
    from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord

    mapped = set(workspace.carried_classes())
    assert {Enrollment, Sequence, Task, Meeting, Notification, EngageItemRecord, OutreachDraftRecord, EnrollmentRecord, SequenceRecord} <= mapped
    assert {cls.__table__.name for cls in mapped} == set(workspace.CARRIED_TABLES)
