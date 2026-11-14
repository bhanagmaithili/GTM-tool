"""The rebuilt emails: each report's numbers laid out with the kit in render.py."""
from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from gtm.modules.reports.render import Cell, Document, Email, Section, Table, email, number, percent
from gtm.modules.reports.schemas import ActivityGoal, ActivityReport, DigestReport, PodReport, PodRow, PodTotals
from gtm.modules.reports.settings import Targets
from gtm.platform.config import get_settings

FOOTER = "Sent by Beacon CRM. Who gets this, and when, is set in Settings → Reports."

POD_CHANGES = [
    "Calls are read from the disposition picked when they were logged, so renaming a disposition no longer changes the counts.",
    "Connected, voicemail, no answer and no outcome don't overlap any more, so they add up to the calls. A callback counts as connected.",
    "Booked counts prospects booked on a call, each once, instead of every call marked as booked.",
    "Rejected is gone: it was always 0 for calls logged by hand. A call that failed to connect counts as no answer.",
    "Talk time counts finished call recordings only.",
    "The usual-day comparison uses the five weekdays before the day, and only daily reports flag it.",
    "New: team totals, connected calls against the weekly target, and links to each prospect, account, deal and meeting.",
    "The meeting shown is the first one set up after the call, never a cancelled or moved one.",
]


def app_url(path: str = "") -> str:
    return get_settings().frontend_url.rstrip("/") + path


def bands(targets: Targets) -> str:
    return f"green at {percent(targets.green_min)} of the target or more, amber from {percent(targets.amber_min)}, red below"


def _day(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def span(start: date, end: date) -> str:
    if start == end:
        return _day(start)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start:%A} {start.day} to {_day(end)}"
    return f"{start:%A} {start.day} {start:%B} to {_day(end)}" if start.year == end.year else f"{_day(start)} to {_day(end)}"


def pod_subject(report: PodReport) -> str:
    """The classic subjects, kept so the team's mail filters still match."""
    p = report.period
    if p.type == "daily":
        return f"{report.label} Daily Call Report - {p.start.isoformat()}"
    if p.type == "weekly":
        return f"{report.label} Weekly Call Report - {p.start.isoformat()} to {p.end.isoformat()}"
    return f"{report.label} Call Report - {p.start.isoformat()} to {p.end.isoformat()}"


def _target(row: PodRow | PodTotals) -> Cell | None:
    if row.target is None:
        return None
    return Cell(f"{row.connected} / {number(row.target)}", rag=row.rag)


def _pod_cells(name: Cell, row: PodRow | PodTotals, average: float | None, daily: bool) -> list:
    cells = [name, row.calls, Cell(str(row.connected), note=percent(row.connect_rate)), row.voicemail, row.no_answer, row.unknown,
             row.booked, row.talk_minutes, _target(row)]  # fmt: skip
    return [*cells, average] if daily else cells


def pod_email(report: PodReport, targets: Targets, *, notes: bool) -> Email:
    daily = report.period.type == "daily"
    kind = {"daily": "daily ", "weekly": "weekly "}.get(report.period.type, "")
    headers = ["Rep", "Calls", "Connected", "Voicemail", "No answer", "No outcome", "Booked", "Talk min", "Connected vs target"]
    if daily:
        headers.append("Usual day")
    rows = [
        _pod_cells(Cell(r.name, muted=r.user_id is None, note="not an active user" if r.user_id is None else None), r, r.average, daily)
        for r in report.rows
    ]
    t = report.totals
    attention = [f"• {r.name}: {flag}" for r in report.rows for flag in r.flags]
    booked_rows = [[
        Cell(b.prospect.name, href=b.prospect.url, note=b.title) if b.prospect else Cell("No prospect on the call", muted=True),
        Cell(b.account.name, href=b.account.url, pills=[*([("MQL", "mql")] if b.mql else []), *((e, "event") for e in b.events[:2]),
             *([(f"+{len(b.events) - 2}", "muted")] if len(b.events) > 2 else [])]) if b.account else None,
        Cell(b.deal.name, href=b.deal.url) if b.deal else None,
        Cell(b.meeting_label, href=b.meeting.url) if b.meeting else Cell(b.meeting_label, muted=True),
        Cell(b.rep, note=f"booked {b.booked_at:%d %b}"),
    ] for b in report.booked]  # fmt: skip
    tiles = [("Calls", number(t.calls), None), ("Connected", number(t.connected), f"{percent(t.connect_rate)} of calls"),
             ("Prospects booked", number(t.booked), None), ("Talk time", f"{number(t.talk_minutes)} min", "recorded calls")]  # fmt: skip
    if t.target is not None:
        tiles.append(("Connected vs target", f"{t.connected} / {number(t.target)}", f"{percent(t.connected / t.target)} of the target"))
    sections = [Section("By rep", [Table(headers, rows, frozenset(range(1, len(headers))), total=_pod_cells(Cell("Team"), t, None, daily),
                                         empty="Nobody is on this pod's roster. Add reps in Settings → Reports.")])]  # fmt: skip
    if attention:
        sections.append(Section("Needs attention", attention, count=len(attention)))
    sections.append(Section("Prospects booked", [Table(["Prospect", "Account", "Deal", "Meeting", "Rep"], booked_rows,
                                                       empty="No prospects were booked on a call in this period.")], count=len(report.booked)))  # fmt: skip
    how = [
        "A call is one Aircall call (all its rows together) or one call logged by hand, credited to whoever made it. Aircall calls go to "
        "the agent who took them; old ones with no agent go to the deal's owner, then the prospect's.",
        "Connected: the rep spoke to someone, callbacks included, read from the disposition picked when the call was logged. Calls "
        "logged before dispositions were stored are read from their outcome, then their length (a minute or more counts as connected).",
        "Voicemail, no answer and no outcome are the calls that didn't connect; with connected they add up to the calls.",
        "Booked: prospects booked on a call (a disposition that books a meeting), each counted once, for the first rep who booked them.",
        "Talk min: minutes of the rep's finished call recordings in the period.",
        f"Connected vs target: the weekly connected-calls target in Settings → Targets, for the period's weekdays; {bands(targets)}.",
        *(["Usual day: calls a day over the five weekdays before."] if daily else []),
        report.timezone,
    ]
    doc = Document(
        title=f"{report.label} {kind}call report", subtitle=span(report.period.start, report.period.end), tiles=tiles, sections=sections,
        how_we_count=how, what_changed=POD_CHANGES if notes else None, footer=FOOTER, app_url=app_url("/settings/reports"),
    )  # fmt: skip
    return email(pod_subject(report), doc)


ACTIVITY_CHANGES = [
    "Calls made through Aircall count now; the classic report counted only calls a rep logged by hand.",
    "Connected follows the disposition picked when the call was logged, the same rule as the pod reports. A callback counts as connected.",
    "New: prospects booked on a call, WhatsApp touches, and each rep's connected calls, emails and bookings against their weekly targets.",
    "Anyone on a pod roster is listed, whatever their role, as well as every SDR and AE.",
    "Emails sent from our domains by addresses not linked to anyone are shown as a total instead of being left out. Emails are counted as before.",
]

DIGEST_CHANGES = [
    "Each deal shows once, from the stage it started the week in to the one it ended in. New deals, and deals that came back to where they started, aren't moves.",
    "Won and lost deals come first; prospect-pipeline and deleted deals are left out.",
    "Flagged accounts appear once, while they're still flagged; deleted and merged accounts are left out.",
    "Prospects marked DND now shows them. The classic digest looked for a value no disposition has, so it was always empty.",
    "Imports say what they were: account uploads, prospect CSVs, marketing lists or Prospecting.",
    "Every deal, account and prospect links into the app.",
]


def weekly_subject(name: str, start: date, end: date) -> str:
    """The classic subject, kept so the team's mail filters still match."""
    return f"{name} — {start.strftime('%b %d')}–{end.strftime('%b %d, %Y')}"


def _when(at: datetime, tz: ZoneInfo) -> str:
    local = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(tz)
    return f"{local:%a} {local.day} {local:%b}, {local.hour % 12 or 12}:{local:%M %p}"


def _goal(value: int, goal: ActivityGoal | None, note: str | None = None) -> Cell:
    if goal is None:
        return Cell(number(value), note=note)
    return Cell(number(value), rag=goal.rag, note=" · ".join(p for p in (f"of {number(goal.target)}", note) if p))


def activity_email(report: ActivityReport, targets: Targets, *, notes: bool) -> Email:
    t = report.totals
    rows = [[
        Cell(r.name, note=r.role.upper() if r.role in ("sdr", "ae") else r.role.title()), r.calls,
        _goal(r.connected, r.connected_goal, percent(r.connect_rate)), _goal(r.booked, r.booked_goal),
        _goal(r.emails_sent, r.emails_goal, f"{r.manual_emails} manual · {r.instantly_emails} Instantly"), r.replies, r.linkedin, r.whatsapp, r.imessage, r.video_pitch,
    ] for r in report.rows]  # fmt: skip
    total = [Cell("Team"), t.calls, Cell(number(t.connected), note=percent(t.connect_rate)), t.booked,
             Cell(number(t.emails_sent), note=f"{t.manual_emails} manual · {t.instantly_emails} Instantly"), t.replies, t.linkedin, t.whatsapp, t.imessage, t.video_pitch]  # fmt: skip
    headers = ["Rep", "Calls", "Connected", "Booked", "Emails sent", "Replies", "LinkedIn", "WhatsApp", "iMessage", "Video pitch"]
    parts: list = [Table(headers, rows, frozenset(range(1, len(headers))), total=total, empty="No SDRs or AEs are active.")]
    if t.unattributed_emails:
        parts.append(f"{number(t.unattributed_emails)} more emails went out from our domains from addresses that aren't linked to anyone, so no row includes them.")
    sections = [Section("By rep", parts)]
    attention = [f"• {r.name}: {flag}" for r in report.rows for flag in r.flags]
    if attention:
        sections.append(Section("Needs attention", attention, count=len(attention)))
    tiles = [("Calls", number(t.calls), f"{number(t.connected)} connected"), ("Emails sent", number(t.emails_sent), f"{number(t.replies)} replies"),
             ("LinkedIn and by hand", number(t.linkedin + t.whatsapp + t.imessage + t.video_pitch), "LinkedIn, WhatsApp, iMessage, video pitch"), ("Prospects booked", number(t.booked), "on a call")]  # fmt: skip
    how = [
        "Calls, connected and booked follow the pod reports' rule: one Aircall call or one call logged by hand, credited to whoever made it; "
        "connected means the rep spoke to someone; booked counts prospects booked on a call, each once.",
        "Emails sent: emails that went out from the rep's own mailbox or alias, each email once. Manual: sent by hand (logged, synced from "
        "a mailbox, or copied to Zippy). Instantly: sent by an Instantly campaign.",
        "Replies: replies to the rep's outreach; a reply that names no mailbox goes to the deal's owner, then the prospect's.",
        "LinkedIn, WhatsApp, iMessage and Video pitch: touches the rep logged or marked sent by hand, whatever the outcome. They are not checked.",
        f"Targets: the weekly targets in Settings → Targets, for the period's weekdays; {bands(targets)}.",
        f"The week runs Monday to Sunday in {report.timezone} time.",
    ]
    doc = Document(
        title="Team activity report", subtitle=span(report.period.start, report.period.end), tiles=tiles, sections=sections, how_we_count=how,
        what_changed=ACTIVITY_CHANGES if notes else None, footer=FOOTER, app_url=app_url("/settings/reports"),
    )  # fmt: skip
    return email(weekly_subject("Team Activity Report", report.period.start, report.period.end), doc)


def _money(amount: float | None) -> str | None:
    return f"${amount:,.0f}" if amount else None


OUTCOME_PILLS = {"won": ("Won", "event"), "lost": ("Lost", "mql"), "parked": ("Parked", "muted"), "forward": ("Forward", "event"), "back": ("Back", "muted")}


def digest_email(report: DigestReport, *, notes: bool) -> Email:
    tz = ZoneInfo(report.timezone)
    closed = [m for m in report.moves if m.outcome in ("won", "lost")]
    moved = [m for m in report.moves if m.outcome not in ("won", "lost")]

    def deal(m) -> Cell:
        return Cell(m.deal.name, href=m.deal.url, note=m.account.name if m.account else None)

    won = [m for m in closed if m.outcome == "won"]
    sections = []
    if closed:
        sections.append(Section("Won and lost", [Table(["Deal", "Result", "Value", "By", "When"], [
            [deal(m), Cell(m.to_stage, pills=[OUTCOME_PILLS[m.outcome]]), _money(m.amount), m.by, _when(m.at, tz)] for m in closed
        ], frozenset({2}))], count=len(closed)))  # fmt: skip
    sections += [
        Section("Stage moves", [Table(["Deal", "Move", "By", "When"], [
            [deal(m), Cell(f"{m.from_stage} → {m.to_stage}", pills=[OUTCOME_PILLS[m.outcome]]), m.by, _when(m.at, tz)] for m in moved
        ], empty="No deal changed stage this week.")], count=len(moved)),
        Section("Accounts flagged", [Table(["Account", "Marked as", "Reason", "By", "When"], [
            [Cell(a.account.name, href=a.account.url), a.status, Cell(a.reason or "—", muted=not a.reason), a.by, _when(a.at, tz)] for a in report.accounts
        ], empty="No account was marked DND, Not a Fit or Reach Out Later.")], count=len(report.accounts)),
        Section("Prospects marked DND", [Table(["Prospect", "Account", "By", "When"], [
            [Cell(p.prospect.name, href=p.prospect.url), Cell(p.account.name, href=p.account.url) if p.account else None, p.by, _when(p.at, tz)]
            for p in report.prospects
        ], empty="No prospect was marked DND.")], count=len(report.prospects)),
        Section("Imports", [Table(["File", "Kind", "Accounts", "By", "When"], [
            [i.name, {"accounts": "Account upload", "prospects": "Prospect CSV", "marketing": "Marketing", "prospecting": "Prospecting"}[i.kind],
             i.accounts, i.by, _when(i.at, tz)] for i in report.imports
        ], frozenset({2}), empty="Nothing was imported.")], count=len(report.imports)),
    ]  # fmt: skip
    tiles = [
        ("Deals moved", number(len(report.moves)), f"{len(won)} won · {len(closed) - len(won)} lost"),
        ("Accounts flagged", number(len(report.accounts)), None), ("Prospects marked DND", number(len(report.prospects)), None),
        ("Accounts imported", number(sum(i.accounts for i in report.imports)), f"{len(report.imports)} imports"),
    ]  # fmt: skip
    how = [
        "Stage moves: each live deal whose stage changed, from the stage it started the week in to the one it ended in. New deals and "
        "deals back where they started aren't moves; prospect-pipeline and deleted deals are left out. Parked: out of the active "
        "pipeline without being lost.",
        "Accounts flagged: accounts last marked DND, Not a Fit or Reach Out Later this week, once each.",
        "Prospects marked DND: prospects whose status was last set to DND this week.",
        "Imports: uploads and lists that added accounts this week.",
        f"The week runs Monday to Sunday in {report.timezone} time.",
    ]
    doc = Document(
        title="Weekly CRM digest", subtitle=span(report.period.start, report.period.end), tiles=tiles, sections=sections, how_we_count=how,
        what_changed=DIGEST_CHANGES if notes else None, footer=FOOTER, app_url=app_url(),
    )  # fmt: skip
    return email(weekly_subject("Weekly CRM Digest", report.period.start, report.period.end), doc)
