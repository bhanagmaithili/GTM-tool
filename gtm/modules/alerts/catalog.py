"""The built-in alert rules and the settings each one takes. Rules start off unless they say otherwise; nothing about who
gets one is hard-coded."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

FieldKind = Literal["number", "people", "weekday"]


@dataclass(frozen=True)
class SettingField:
    key: str
    label: str
    kind: FieldKind
    default: Any
    hint: str | None = None
    unit: str | None = None
    min: int | None = None
    max: int | None = None


@dataclass(frozen=True)
class RuleDef:
    key: str
    label: str
    description: str
    who: str
    fields: list[SettingField] = field(default_factory=list)
    # On until someone switches it off (only for news people expect, like a reply, or a habit the Head of Sales asked for from day one).
    starts_on: bool = False
    # Sent the moment it happens (by the code that sees it), not by the hourly run.
    on_event: bool = False
    # The hourly job also sends a browser push with the bell row; False keeps a rule in the bell only.
    push: bool = True

    def defaults(self) -> dict[str, Any]:
        return {f.key: f.default for f in self.fields}


def _people(key: str, label: str, hint: str | None = None) -> SettingField:
    return SettingField(key, label, "people", [], hint)


RULES: list[RuleDef] = [
    RuleDef("reply_received", "A prospect replied",
            "A prospect answered an email, in a mailbox the CRM reads or in an Instantly campaign. Instantly replies land outside Gmail, so the prospect's owner"
            " wouldn't see them otherwise. Sent within minutes, once per reply. Opens and link clicks never alert: Apple Mail opens every email and link"
            " scanners click every link, so they fire without a person.",
            "The prospect's SDR (their AE when they have no SDR), unless the reply came into their own mailbox, and the people below.",
            [_people("notify", "Also tell")], starts_on=True, on_event=True),
    RuleDef("lead_waiting", "A lead is waiting for approval",
            "A lead from a sender (website forms, LinkedIn lead forms) that nobody has accepted or rejected this long after it came in. Each lead is told once. Imported lists"
            " aren't, since an approver imported them, and only leads from the last week count when the rule is switched on.",
            "The lead approvers named in Settings → Lead routing (with nobody named there, whoever has \"Approve inbound leads\"), and the people below.",
            [SettingField("after_hours", "Tell them after", "number", 1, unit="hours", min=0, max=72), _people("notify", "Also tell")]),
    RuleDef("approval_waiting", "An event approval is waiting",
            "An event approval (qualification, commercial, finance or a small request like booth, shipping, gifts or travel) that the person whose turn it is hasn't answered"
            " this long after it was asked, or after it came back to them. Each one is told once. Off until switched on.",
            "Whoever's turn it is in the order set in Events settings (any admin when no order is set), and the people below.",
            [SettingField("after_hours", "Tell them after", "number", 24, unit="hours", min=1, max=336), _people("notify", "Also tell")], push=False),
    RuleDef("checklist_overdue", "An event checklist item is overdue",
            "An open event checklist item past its due date. The item's owner hears first; if it stays open the first escalation hears, and later the last. Each is told once per item."
            " Who is in each step is yours to choose; nobody is named by default. Off until switched on.",
            "The item's owner, then the people below as the days pass.",
            [SettingField("owner_after_days", "Tell the owner after", "number", 1, unit="days overdue", min=0, max=60),
             SettingField("first_after_days", "Then tell", "number", 3, unit="days overdue", min=1, max=90), _people("first_notify", "Marketing items: first escalation", "For a marketing-owned item."),
             SettingField("last_after_days", "Finally tell", "number", 7, unit="days overdue", min=1, max=180), _people("last_notify", "Marketing items: last escalation", "For example whoever runs the day review."),
             _people("sales_first_notify", "Sales items: first escalation", "For a sales-owned item (account outreach, meeting confirmation, hot-lead follow-up)."),
             _people("sales_last_notify", "Sales items: last escalation")]),
    RuleDef("first_meeting_unmarked", "A first meeting isn't marked",
            "A held first meeting the AE hasn't marked qualified, not qualified or a no-show. Points depend on it.",
            "The meeting's AE; once the AE's deadline passes, the people below and the meeting's SDR too.",
            [SettingField("remind_after_hours", "Remind the AE after", "number", 24, unit="hours", min=1, max=168),
             _people("escalate_to", "Then tell", "Once the AE's deadline passes. The meeting's SDR is told as well.")]),
    RuleDef("meeting_follow_up_missing", "A deal isn't updated after a meeting",
            "A held client meeting whose deal hasn't had its next step or stage updated since.",
            "The deal's AE.",
            [SettingField("after_hours", "Remind after", "number", 24, unit="hours", min=1, max=168)]),
    RuleDef("meddpicc_pending", "MEDDPICC is pending",
            "Each morning, one reminder per AE listing their deals whose MEDDPICC is behind what the deal's stage asks (Settings → Pipeline → Stage rules):"
            " a level below the stage's, or notes that don't back it. It repeats every day until each deal is caught up, and Open in CRM goes to the first"
            " deal. Deals after Demo scheduled and before Closed Won count. The email is the deal cycle reminder's, in Settings → Notifications.",
            "The deal's AE.", starts_on=True, on_event=True),
    # How long a deal sits first is the sales plan's "Deal review after" (Settings → Sales plan): the comp plan's number lives in one place.
    RuleDef("deal_review_due", "A deal has no stage progress",
            "An opportunity (a deal in the plan's qualified stages) that has sat in one stage for {stall_days} days, the sales plan's \"Deal review after\", goes to a deal"
            " review, as the comp plan says. Deals already past it when the rule is switched on aren't sent in one go; the pipeline's Over stage limit filter lists them.",
            "The deal's AE, and a review task for each person below.",
            [SettingField("catch_up_days", "Only deals that passed it in the last", "number", 7, unit="days", min=1, max=365),
             _people("reviewers", "Review with")]),
    RuleDef("pipeline_coverage_low", "An AE's pipeline is thin",
            "Open qualified pipeline under the plan's multiple of next quarter's quota.",
            "The AE, and the people below. Checked once a week.",
            [SettingField("weekday", "Check on", "weekday", 0), _people("notify", "Also tell")]),
    RuleDef("sdr_behind_pace", "An SDR is behind pace",
            "Points this month under a share of where the pace says they should be by now.",
            "The SDR, and the people below. At most once a week.",
            [SettingField("from_day", "Start checking on day", "number", 10, unit="of the month", min=1, max=28),
             SettingField("pace_line", "When under", "number", 70, unit="% of pace", min=10, max=100), _people("notify", "Also tell")]),
    RuleDef("plan_milestone", "Someone crosses a plan line",
            "An SDR passing the plan's monthly lines, or an AE passing the year's lines. Good news, sent once each.",
            "The person, and the people below.",
            [_people("notify", "Also tell")]),
    RuleDef("plan_watch", "Targets missed in a row",
            "The comp plan's review triggers for SDRs: under the points quota, or under the activity gate, so many months running.",
            "Only the people below.",
            [SettingField("quota_months", "Points quota missed", "number", 3, unit="months in a row", min=2, max=12),
             SettingField("activity_months", "Activity gate missed", "number", 2, unit="months in a row", min=2, max=12), _people("notify", "Tell")]),
    RuleDef("team_activity_drop", "The team's activity is falling",
            "The whole team's client meetings, calls or connected calls over the last four weeks, against the four weeks before, fell by more than"
            " the share below. Each rep's own numbers can look like a quiet week while the team's slide; this says so. Measures with under 10 in the"
            " earlier four weeks aren't compared.",
            "Only the people below. Checked once a week.",
            [SettingField("weekday", "Check on", "weekday", 0), SettingField("drop_percent", "When down by", "number", 25, unit="%", min=5, max=90),
             _people("notify", "Tell")]),
    RuleDef("goodies_shortfall", "An event's goodies are short",
            "An event within the weeks below (four by default) has goodies allocated, and the inventory holds fewer than every upcoming event takes. Told once per event and item.",
            "The people below and the event's own people.",
            [SettingField("weeks_before", "Check from", "number", 4, unit="weeks", min=1, max=26), _people("notify", "Tell")]),
    RuleDef("event_accounts_unowned", "An event's accounts have no owner",
            "An event starts within the weeks set in Settings → Events (four by default) and a company on its account list has no AE and no SDR. Said once a week per event"
            " until every company has someone. It only tells; it never assigns anyone.",
            "The people going to the event, and the people below.",
            [_people("notify", "Also tell")]),
    RuleDef("event_accounts_review", "Event accounts are waiting for review",
            "An event has imported accounts waiting for an approver. One alert per event per day while any wait, with how many, linking to the event's Accounts tab; it clears when none are waiting."
            " In the bell only: nothing is emailed or posted to chat, and nothing is approved for anyone. Off until an admin switches it on.",
            "Everyone who may approve an event's accounts (a personal grant in Settings → Permissions, or an admin-level role), and the people below.",
            [_people("notify", "Also tell")], push=False),
    RuleDef("event_hot_lead", "A hot event lead has had no follow-up",
            "A lead rated hot at an event booth that, this long after it was captured, has no demo or meeting and hasn't been ended (converted to a deal, not interested, no response or closed)."
            " One alert per lead, ever. In the bell only: nothing is emailed or posted to chat, and no lead is changed. Off until an admin switches it on.",
            "The person who captured the lead (the lead's owner when they have left).",
            [SettingField("after_days", "Tell them after", "number", 2, unit="days", min=1, max=14)], push=False),
]
BY_KEY = {rule.key: rule for rule in RULES}
