"""Zippy reads the sales plan: someone's points or attainment against the plan's numbers, the targets behind the gate,
and first meetings still waiting on an AE's call. A person reads their own; admins and the Head of Sales read anyone's."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from gtm.modules.assistant.toolkit import Tool, ToolContext
from gtm.modules.plan import attainment
from gtm.modules.plan import partner_plan
from gtm.modules.plan import service as plan_service
from gtm.modules.plan.schemas import FirstMeeting, Measure
from gtm.platform import workspace
from gtm.platform.identity import UserRecord


class PlanParams(BaseModel):
    person: str | None = Field(None, max_length=120, description="A teammate's name, only for admins and the Head of Sales; empty for the person asking.")


def _measures(measures: list[Measure]) -> list[dict[str, Any]]:
    return [{"what": m.label, "value": m.value, "target": m.target, "percent": m.percent, "unit": m.unit} for m in measures if m.tracked]


def _meetings(meetings: list[FirstMeeting]) -> list[dict[str, Any]]:
    return [{"account": m.account.name, "on": m.at.date().isoformat(), "status": m.status, "motion": m.motion, "points": m.points if m.counted else 0,
             "ae": m.ae.name if m.ae else None, "sdr": m.sdr.name if m.sdr else None, "due": m.due.isoformat(), "cutoff": m.cutoff.isoformat()}
            for m in meetings]  # fmt: skip


async def get_plan(ctx: ToolContext, p: PlanParams) -> dict[str, Any]:
    user_id = ctx.actor.user_id
    if p.person:
        if not ctx.actor.can("view_team_scorecards"):
            return {"error": "Only admins and the Head of Sales read other people's plans. You can read your own."}
        found = (await ctx.session.execute(
            select(UserRecord.id, UserRecord.name).where(UserRecord.is_active.is_(True), func.lower(UserRecord.name).contains(p.person.strip().lower())).limit(5)
        )).all()  # fmt: skip
        if len(found) != 1:
            return {"error": "No teammate by that name." if not found else "Several teammates match: " + ", ".join(r.name for r in found)}
        user_id = found[0].id
    card = await plan_service.for_person(ctx.session, user_id)
    plan_ctx, _ = await plan_service.context(ctx.session)
    rules = plan_ctx.settings
    out: dict[str, Any] = {
        "person": card.person.name,
        "measured_as": card.plan_role or "not on the plan",
        "plan": {"points_per_motion": {m.key: m.points for m in rules.motions}, "sdr_monthly_points": rules.sdr.monthly_points,
                 "sdr_ramp_points": rules.sdr.ramp_points, "activity_gate_percent": rules.sdr.activity_gate, "ae_quarter_quotas": rules.ae.quarter_quotas,
                 "qualify_within_business_days": rules.qualify_within_days, "unmarked_lapse_after_business_days": rules.qualify_cutoff_days,
                 "note": "Attainment only: the CRM counts points and first-year ACV; Finance works out pay, so never quote money a rep earns."},
    }  # fmt: skip
    if card.sdr:
        s = card.sdr
        out["sdr"] = {"month": s.month_label, "points": s.points, "quota": s.quota, "attainment_percent": s.attainment, "line_passed": s.band,
                      "waiting_on_ae_meetings": s.pending_meetings, "waiting_on_ae_points": s.pending_points, "points_on_pace_today": s.expected_by_now, "ramp_month": s.ramp,
                      "quarter": {"label": s.quarter_label, "points": s.quarter_points, "quota": s.quarter_quota, "attainment_percent": s.quarter_attainment},
                      "activity": _measures(s.activity), "activity_gate_met": s.gate_met, "first_meetings": _meetings(s.meetings)}  # fmt: skip
    if card.ae:
        a = card.ae
        out["ae"] = {"quarter": {"label": a.quarter_label, "booked_usd": a.quarter_booked, "quota_usd": a.quarter_quota, "attainment_percent": a.quarter_attainment},
                     "year": {"label": a.year_label, "booked_usd": a.year_booked, "quota_usd": a.year_quota, "attainment_percent": a.year_attainment,
                              "line_passed": a.gate, "next_line": a.next_gate},
                     "ramp": a.ramp, "activity": _measures(a.activity), "pipeline": _measures(a.pipeline), "gate_met": a.gate_met,
                     "won": [{"deal": w.name, "acv_usd": w.acv_usd, "won_on": w.won_on.isoformat() if w.won_on else None, "founder": w.founder_role} for w in a.won],
                     "first_meetings_to_mark": _meetings(a.waiting)}  # fmt: skip
    return out


class AttainmentParams(BaseModel):
    offset: int = Field(0, ge=-8, le=4, description="Fiscal quarters from this one: 0 this quarter, -1 last, 1 next.")


async def _partner_attainment(ctx: ToolContext) -> dict[str, Any]:
    plan = await partner_plan.partner_plan(ctx.session, datetime.now(UTC).date())
    return {
        "workspace": "Partnerships", "target_usd": float(plan.target_arr), "target_deals": plan.target_deals, "period": f"{plan.period_start} to {plan.period_end}",
        "attained_usd": float(plan.attained_arr), "attained_deals": plan.attained_deals, "percent_of_target": round(plan.pct_arr * 100, 1),
        "pace_usd_by_today": float(plan.pace_arr), "on_pace": plan.on_pace, "deals": [{"deal": d.name, "partner": d.partner, "stage": d.stage, "arr_usd": d.arr, "kind": d.kind} for d in plan.deals],
        "how": "The Partnerships team target, shared by the team: new ARR from closed-won sales deals a partner sourced or co-sold, plus partner deals signed, enabled or active with a value.",
    }


async def get_attainment(ctx: ToolContext, p: AttainmentParams) -> dict[str, Any]:
    if workspace.current(ctx.session) == workspace.PARTNER:
        return await _partner_attainment(ctx) if ctx.actor.can("partner_workspace") else {"error": "Only the partnerships team reads the Partnerships target."}
    if workspace.current(ctx.session) == workspace.MARKETING:
        return {"error": "Marketing has no target of its own yet. Sales' and Partnerships' are theirs; don't present either as Marketing's."}
    if not ctx.actor.can("view_team_scorecards"):
        return {"error": "Only admins and the Head of Sales read the team's attainment. get_plan has the person's own."}
    a = await attainment.report(ctx.session, p.offset)
    return {
        "quarter": a.quarter_label, "past": a.past, "coverage_multiple": a.coverage_multiple, "qualified_stages": a.qualified_stages,
        "team": {"quota_usd": a.quota, "closed_usd": a.closed, "attainment_percent": a.attainment, "qualified_pipeline_usd": a.pipeline,
                 "pipeline_goal_usd": a.pipeline_goal, "coverage_percent": a.coverage},
        "by_ae": [{"ae": r.person.name, "quota_usd": r.quota, "closed_usd": r.closed, "attainment_percent": r.attainment, "qualified_pipeline_usd": r.pipeline,
                   "pipeline_goal_usd": r.pipeline_goal, "coverage_percent": r.coverage, "ramp": r.ramp,
                   "won": [{"deal": w.name, "url": f"/deals/{w.id}", "acv_usd": w.amount} for w in r.won],
                   "biggest_open": [{"deal": d.name, "url": f"/deals/{d.id}", "stage": d.stage, "acv_usd": d.amount, "close": d.on} for d in r.open[:5]]}
                  for r in a.rows],
        "how": "Attainment: first-year ACV won in the quarter against quota. Coverage: open qualified pipeline against the goal (quota times the multiple).",
    }  # fmt: skip


TOOLS = [
    Tool("get_plan", "Someone's standing on the FY27 sales plan as the CRM counts it: an SDR's points against quota (M1 2, M2 and M4 1) with "
         "first meetings and the activity gate, or an AE's first-year ACV against quota with the activity and pipeline targets. The person "
         "asking by default; admins and the Head of Sales may name a teammate. Use for 'where do I stand', 'what do I need for 70%' and "
         "'will this meeting count'.", PlanParams, get_plan, "Checking the plan", lambda p: f"Checked {p.person}'s plan" if p.person else "Checked the plan"),
    Tool("get_attainment", "The team's quarter against quota, the Head of Sales' view: each AE's quota, first-year ACV closed, attainment, open "
         "qualified pipeline and coverage of the pipeline goal (3x quota), with the deals behind them. Admins and the Head of Sales only. Use for "
         "'where are we against quota', 'pipeline coverage' and 'who's behind'.", AttainmentParams, get_attainment, "Checking attainment",
         lambda p: "Checked attainment"),
]
