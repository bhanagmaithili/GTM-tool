"""The Marketing action-item import: rows read cleanly, the plan counts what would happen, and apply is idempotent and all-or-none."""
from __future__ import annotations

from sqlalchemy import text

from gtm.tools import marketing_action_import as tool
from tests.gtm.factories import make_user

HEADER = "external_id,program,channel,channel_mapped,title,owner_email,owner_name,assignable,approver_email,approver_name,due_date,type,done_when,depends_on,recurring,status,blocked_reason,source_note\n"
ROWS = [
    "M-001,A Be found,Blog articles,yes,Write post,ana@x.example,Ana,yes,boss@x.example,Boss,2026-11-20,content,Live,,weekly,To do,,src one",
    "M-002,A Be found,Lead routing,yes,Fix routing,,Marketing agent (Claude),no,boss@x.example,Boss,2026-11-21,conversion fix,Done,M-001,none,Blocked,waiting on Studio,src two",
    "M-003,Z New,Anything,yes,Odd one,ghost@x.example,Ghost,yes,nobody@x.example,Nobody,2026-11-22,task,,,none,To do,,",
    "M-001,A Be found,Blog articles,yes,Again,,,no,,,,task,,,none,To do,,",
    "M-005,A Be found,Blog articles,yes,,,,no,,,,task,,,none,To do,,",
    "M-006,A Be found,Blog articles,yes,Bad date,,,no,,,not-a-date,task,,,none,To do,,",
]


def _csv(tmp_path):
    path = tmp_path / "backlog.csv"
    path.write_text(HEADER + "\n".join(ROWS) + "\n")
    return str(path)


async def _users(db_session):
    await make_user(db_session, email="ana@x.example")
    return await make_user(db_session, email="boss@x.example")


async def test_the_plan_counts_matched_unmatched_unassigned_and_bad_rows(db_session, tmp_path):
    await _users(db_session)
    await db_session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('task', 'marketing_program', CAST(:o AS jsonb), now())"), {"o": '[{"value": "A Be found", "label": "A Be found", "items": ["Blog articles"]}]'})
    rows = tool.parse(_csv(tmp_path))
    assert next(r for r in rows if r.external_id == "M-002").channel is None  # conversion fix: channel left blank
    assert next(r for r in rows if r.external_id == "M-006").problems == ["bad due date 'not-a-date'"]

    plan = await tool.build_plan(db_session, rows)

    assert [r.external_id for r in plan.new] == ["M-001", "M-002", "M-003"]
    assert len(plan.skipped) == 3  # the repeated id, the row with no title and the bad date
    assert plan.counts["unassigned (no owner in file)"] == 1 and plan.counts["unmatched owner"] == 1 and plan.counts["unmatched approver"] == 1 and plan.counts["program not on the list"] == 1 and plan.counts["blocked"] == 1 and plan.counts["repeating"] == 1


async def test_apply_creates_marketing_tasks_once_with_owner_approver_and_dependency(db_session, tmp_path):
    await _users(db_session)
    rows = [r for r in tool.parse(_csv(tmp_path)) if not r.problems and r.external_id != "M-003"]
    plan = await tool.build_plan(db_session, rows)
    assert await tool.apply(db_session, plan, plan.users["boss@x.example"]) == 2

    got = {r.import_key: r for r in (await db_session.execute(text("SELECT import_key, workspace, assigned_to_id, approver_id, recurrence, depends_on_id, id, description, channel, status FROM tasks WHERE import_key IS NOT NULL"))).all()}
    assert got["M-001"].workspace == "marketing" and got["M-001"].assigned_to_id == plan.users["ana@x.example"] and got["M-001"].recurrence == "weekly"
    assert got["M-002"].assigned_to_id is None and got["M-002"].channel is None and got["M-002"].depends_on_id == got["M-001"].id and got["M-002"].status == "open"
    assert "Marketing agent (Claude)" in got["M-002"].description and "Blocked: waiting on Studio" in got["M-002"].description

    again = await tool.build_plan(db_session, rows)
    assert (len(again.new), len(again.existing)) == (0, 2)  # running it twice never doubles a task


def test_programs_needed_lists_each_programs_channels():
    rows = [tool.Row("a", "P", "x", "t", "", "", "", None, "task", None, [], None, "", "", "", ""), tool.Row("b", "P", "y", "t", "", "", "", None, "task", None, [], None, "", "", "", "")]
    assert tool.programs_needed(rows) == {"P": ["x", "y"]}
