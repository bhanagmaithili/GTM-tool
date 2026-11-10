"""Deal alerts: from what the CRM holds to the lines of the post, and who each is for.

A faithful port of the v14 mock Data validated against production (10 Nov 2026): conditions found on each open Sales deal (events told once, states while
true), one owner per line, the recheck at posting time, then the daily and weekly posts. Pure: it reads ``Data`` and returns text, so it is testable."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from gtm.modules.dealalerts.core import (
    ACTIVE_STATE_STAGES,
    ALSO,
    BEHIND_HARD_FACTOR,
    CLOSED,
    CLOSE_HARD_DAYS,
    DAYS,
    EARLY,
    ESCALATE_JOHN,
    FYI_DAYS,
    HYGIENE_OFF,
    LABEL,
    MEETING_HOURS,
    MQL_UNWORKED_DAYS,
    NEEDS_OWNER_WHY,
    NOT_HELD,
    NO_QUIET_STAGES,
    ORDER,
    OVERDUE_HARD_DAYS,
    POST_DEMO,
    PT,
    QUIET_DAYS,
    QUIET_DEFAULT,
    QUIET_HARD_DAYS,
    REPROSPECT_IDLE_DAYS,
    SHOWN,
    STALL_DAYS,
    STATE_KINDS,
    WAITING_MAX_DAYS,
    WAIT_HOURS,
    WEEKLY,
    add_business_hours,
    ask_of,
    client_email,
    day,
    event_key,
    is_ack,
    latest_slips,
    nice,
    note_after,
    ours,
    pick_owner,
    plural,
    pt,
    stale_reason,
    step_ask,
    step_phrase,
    thread_after,
)
from gtm.modules.dealalerts.data import Config, Data, Outcome


def build(data: Data, cfg: Config, now: datetime) -> Outcome:
    users, partner_people, deals, acts, last_touch, cal, task_done = data.users, data.partner_people, data.deals, data.acts, data.last_touch, data.cal, data.task_done
    moves, slips, step_actor, meets, first_meeting, studio = data.moves, data.slips, data.step_actor, data.meets, data.first_meeting, data.studio
    john_id, rakesh_id, fallback = cfg.john_id, cfg.rakesh_id, None
    since = now - timedelta(days=DAYS)
    now_pt = now.replace(tzinfo=timezone.utc).astimezone(PT)
    stall = {**STALL_DAYS, **cfg.stall}
    same_company: dict = {}
    for d0 in deals.values():
        if d0["company_id"]: same_company.setdefault(d0["company_id"], set()).add(d0["id"])

    def acted_after(deal_id, after):
        """A person did something on the deal after ``after``: a stage move by a person, an activity logged by a person, or an email we sent."""
        found = [x["created_at"] for x in acts if x["deal_id"] == deal_id and x["created_at"] > after and (x["created_by_id"] or ours(x["email_from"]))]
        found += [m["changed_at"] for m in moves if m["deal_id"] == deal_id and m["changed_at"] > after and m["changed_by_id"]]
        return min(found) if found else None

    def live_meetings(d):
        ids = same_company.get(d["company_id"], set()) | {d["id"]}   # a duplicate deal at the account holds the meeting too (HireVue)
        return [m for m in cal if m["deal_id"] in ids and (m["status"] or "").lower() not in NOT_HELD and m["scheduled_at"]]

    def last_signal(d):
        """(last touch, a meeting is ahead). Touches: every touch activity whoever wrote it (synced mail included), a calendar move our side made,
        and a meeting that was held or booked: the Engagement module's own signals, so an accepted invite counts like a reply (OneTrust)."""
        times = [d["last_activity_at"], last_touch.get(d["id"]), task_done.get(d["id"])]
        ahead = False
        for m in live_meetings(d):
            if m["scheduled_at"] > now: ahead = True
            else: times += [m["scheduled_at"], m["rep_moved_at"] if m["rep_moved_at"] and m["rep_moved_at"] <= now else None, m["updated_at"] if m.get("we_accepted") and m["updated_at"] and m["updated_at"] <= now else None]
        return max((t for t in times if t), default=d["created_at"]), ahead

    conds: list[dict] = []   # every condition found on a deal, posted or dropped, with the reason it was dropped
    def cond(kind, deal, at, text, needed, owner="ae", state=False, expires=None, drop=None, hard=False, quoted=None):
        if deal is None or at is None or at > now:
            return
        if drop is None and not state and kind != "waiting" and event_key(kind, deal["id"], at, owner) in cfg.told:
            drop = "already told"
        if drop is None and deal["stage"] in CLOSED and kind not in ("stage", "stage_back", "fyi"):
            drop = "the deal is closed"
        elif drop is None and not state and at < since:
            drop = f"an event older than {DAYS} days (it was told when it happened)"
        conds.append(dict(kind=kind, deal=deal, at=at, text=text, needed=needed, owner=owner, state=state, expires=expires, drop=drop, hard=hard, quoted=quoted))

    def lower(frm, to): return frm in ORDER and to in ORDER and ORDER.index(to) < ORDER.index(frm)
    for m in moves:
        d = deals.get(m["deal_id"])
        # A move the CRM made itself or a backfill never alerts, nor does the AE's own move.
        if not d or not m["changed_by_id"] or m["changed_by_id"] == d["ae"] or m["changed_at"] < since: continue
        if m["changed_by_id"] in (john_id, rakesh_id):
            # A move by John or Rakesh is FYI only: told once to the owner(s), no ask, no escalation, then let go.
            leader = users[m["changed_by_id"]]["name"]
            for who_id in dict.fromkeys(x for x in (d["ae"], d["sdr_id"]) if x):
                cond("fyi", d, m["changed_at"], f"FYI: moved to {nice(m['to_stage'])} by {leader}.", "", owner="ae" if who_id == d["ae"] else "sdr",
                     drop=None if now - m["changed_at"] <= timedelta(days=FYI_DAYS) else f"an FYI older than {FYI_DAYS} days")
            continue
        lost = m["to_stage"] == "closed_lost"
        back = lower(m["from_stage"], m["to_stage"])
        who = users.get(m["changed_by_id"], {}).get("name") or "someone"
        cond("stage_back" if back or lost else "stage", d, m["changed_at"], f"Moved {'back ' if back else ''}from {nice(m['from_stage'])} to {nice(m['to_stage'])} by {who}.",
             "Check the loss reason is on the deal." if lost else "Say why on the deal." if back else "Check it is right.")
    replies_read = replies_kept = 0
    for x in acts:
        d = deals.get(x["deal_id"])
        if not (d and client_email(x)):
            continue
        replies_read += 1
        # The same reading as the app: what the model read of this message when it arrived (activities.metadata needs_answer), else the plain rule.
        stored = {"true": True, "false": False}.get(str(x.get("needs_answer")).lower())
        if (not stored) if stored is not None else is_ack(x["email_subject"], x["body"]):
            continue
        ask = ask_of(x["body"]) or (studio.get(d["id"]) and "see what they asked for (flagged by the reply reader)") or "see what they wrote"
        replies_kept += 1
        old = (now - x["created_at"]).days > WAITING_MAX_DAYS
        cond("waiting", d, x["created_at"], f"They asked: {ask}", "Reply to them.", owner="reply", state=True,
             drop=f"older than {WAITING_MAX_DAYS} days: not shown as waiting without a reply check" if old else None)
    # Only a deal's FIRST meeting is news, and only for a few hours after it was booked; never a deal already mid-cycle or a recurring series.
    for m in meets:
        d = deals.get(m["deal_id"])
        if d and d["stage"] in EARLY and m["created_at"] == first_meeting.get(m["deal_id"]):
            cond("meeting", d, m["created_at"], f"New meeting booked for {pt(m['scheduled_at'])}.", "Check the brief is ready.", owner="reply", expires=m["created_at"] + timedelta(hours=MEETING_HOURS))
    date_fixes: dict = {}   # open deals whose close date year looks wrong: a data fix, not an event
    def odd_year(value) -> bool:
        try: return not (now.year - 1 <= int(str(value)[:4]) <= now.year + 3)
        except ValueError: return True
    latest_slip = latest_slips(slips)
    for s_ in slips:
        if latest_slip[s_["deal_id"]] is not s_ and not (deals.get(s_["deal_id"]) and odd_year(s_["t"])): continue
        d = deals.get(s_["deal_id"])
        if d and d["stage"] not in CLOSED and (odd_year(s_["t"]) or (s_["f"] and odd_year(s_["f"]))):
            date_fixes[d["id"]] = d
            continue
        # A date already in the past when it was changed, moved to a future one, is a clean-up and not a slip; only a date still ahead being pushed later is.
        if d and d["stage"] not in HYGIENE_OFF and s_["f"] and s_["t"] and s_["t"] > s_["f"] and s_["f"] >= s_["occurred_at"].date().isoformat():
            moved_at = s_["occurred_at"].replace(tzinfo=None)
            reasoned = note_after(acts, d["id"], moved_at)
            cond("close_slip", d, moved_at, f"Close date moved from {s_['f']} to {s_['t']}.", "Update the deal with the reason the close date moved.",
                 drop=f"a note or comment was added after the date moved ({reasoned:%b %d})" if reasoned else None)
    for d in deals.values():
        if d["stage"] in CLOSED:
            continue
        if d["close_date"] and odd_year(d["close_date"].year):
            date_fixes[d["id"]] = d
        seen, ahead = last_signal(d)
        days_quiet = (now - seen).days
        hard_step = False
        if d["stage"] in HYGIENE_OFF:
            # The weekly clean-up's own rules, one per stage; nothing else is said about these deals.
            owner = "ae" if d["ae"] else "sdr"
            if d["stage"] == "reprospect":
                if d["revisit_date"] and d["revisit_date"] <= now.date():
                    cond("reprospect_idle", d, datetime.combine(d["revisit_date"], datetime.min.time()), f"Re-engage date {d['revisit_date']:%b %d} has arrived.", "Reach out again, or move it.", owner=owner, state=True)
                elif days_quiet >= REPROSPECT_IDLE_DAYS and not ahead:
                    cond("reprospect_idle", d, seen + timedelta(days=REPROSPECT_IDLE_DAYS), f"No touch for {days_quiet} days (last {day(seen, now)}).", "Reach out again, or park it.", owner=owner, state=True, quoted=seen)
            else:
                started = d["mql_qualified_at"] or d["created_at"]
                if (now - started).days >= MQL_UNWORKED_DAYS and (not d["ae"] and not d["sdr_id"] or (seen <= started and not ahead)):
                    cond("mql_unworked", d, started + timedelta(days=MQL_UNWORKED_DAYS), f"MQL lead from {started:%b %d} not worked: {'no owner' if not d['ae'] and not d['sdr_id'] else 'no touch yet'}.", "Assign it and reach out.", owner=owner, state=True)
            continue
        # The state alerts below are true or not today: they stay on the list until the thing is fixed, however long ago they began.
        if d["close_date"] and d["close_date"] < now.date() and not odd_year(d["close_date"].year):
            cond("close_slip", d, datetime.combine(d["close_date"] + timedelta(days=1), datetime.min.time()), f"Close date {d['close_date']:%b %d} has passed and the deal is still open.", "Set the new close date and the reason it moved.", state=True, hard=(now.date() - d["close_date"]).days >= CLOSE_HARD_DAYS)
        n = QUIET_DAYS.get(d["stage"], QUIET_DEFAULT)
        if days_quiet >= n:
            next_at = min((m["scheduled_at"] for m in live_meetings(d) if m["scheduled_at"] > now), default=None)
            drop = (f"{nice(d['stage'])} has no momentum check (the CRM's own rule)" if d["stage"] in NO_QUIET_STAGES else
                    f"a meeting is booked for {next_at:%b %d}, so the deal is not quiet" if next_at else None)
            cond("quiet", d, seen + timedelta(days=n), f"No activity for {days_quiet} days (last touch {day(seen, now)}).", "Reach out or update the deal.", state=True, quoted=seen, drop=drop, hard=days_quiet >= QUIET_HARD_DAYS)
        days_in = (now - d["stage_entered_at"]).days if d["stage_entered_at"] else None
        if d["stage"] in stall and days_in is not None and days_in > stall[d["stage"]]:
            cond("behind", d, d["stage_entered_at"] + timedelta(days=stall[d["stage"]]), f"In {nice(d['stage'])} for {days_in} days; usually {stall[d['stage']]}.", "Move it forward, or say why it is stuck.", state=True, hard=days_in > BEHIND_HARD_FACTOR * stall[d["stage"]])
        live = live_meetings(d)
        ahead_at = min((m["scheduled_at"] for m in live if m["scheduled_at"] > now), default=None)
        if d["stage"] in POST_DEMO and not (d["next_step"] or "").strip() and not ahead_at:
            cond("no_next", d, seen, "No next step and no meeting booked.", "Set the next step or book the meeting.", state=True)
        if d["next_step"] and d["next_step_due_at"] and (d["next_step_updated_at"] or datetime.min) <= d["next_step_due_at"] and d["next_step_due_at"] < now:
            actor = step_actor.get(d["id"])
            owner = "sdr" if actor and actor == d["sdr_id"] and d["stage"] in EARLY else "ae"
            due_at, phrase = d["next_step_due_at"], step_phrase(d["next_step"])
            step = f"next step \"{phrase}\" was due {due_at:%b %d}"
            hard_step = (now - due_at).days >= OVERDUE_HARD_DAYS
            held_m = min((m for m in live if due_at - timedelta(days=1) <= m["scheduled_at"] <= now), key=lambda m: m["scheduled_at"], default=None)
            held = held_m["scheduled_at"] if held_m else None
            noted = held and any(x["deal_id"] in same_company.get(d["company_id"], {d["id"]}) and x["type"] == "note" and x["created_at"] > held for x in acts)
            sent = min((x["created_at"] for x in acts if x["deal_id"] == d["id"] and x["created_at"] > due_at and ours(x["email_from"]) and x["type"] == "email"), default=None)
            thread = thread_after(acts, d["id"], due_at)   # a later email either way: the plan may be in it
            at, Step = due_at + timedelta(days=1), step[0].upper() + step[1:]
            if re.search(r"\b(scheduled|booked|confirmed)\b", " ".join((d["next_step"] or "").split()[:4]), re.I):
                cond("overdue_step", d, at, f"{Step}.", "", owner=owner, state=True, hard=hard_step, drop="the step is a status line (scheduled, booked or confirmed), not a task")
            elif noted:
                cond("overdue_step", d, at, f"{Step}.", "", owner=owner, state=True, hard=hard_step, drop="the meeting's outcome is already recorded in a note")
            elif ahead_at:
                cond("overdue_step", d, at, f"{Step}.", "", owner=owner, state=True, hard=hard_step, drop=f"a meeting booked for {ahead_at:%b %d} is the next step")
            elif held:
                # Reps don't record outcomes: the meeting's notes and transcript are already in the CRM. Say what is stale, and what to do about it.
                if held_m["deal_id"] != d["id"]:
                    cond("overdue_step", d, at, f"Two open deals at this account: the {held:%b %d} meeting is on the other one.", "Merge them.", owner=owner, state=True, hard=hard_step)
                else:
                    cond("overdue_step", d, at, f"Next step still reads \"{phrase}\" (due {due_at:%b %d}); the meeting was held {held:%b %d}.", "Update the next step.", owner=owner, state=True, hard=hard_step)
            elif thread:
                cond("overdue_step", d, at, f"{Step}; the thread has moved on since: \"{thread['email_subject'] or 'no subject'}\" ({day(thread['created_at'], now)}).", "Confirm the next step: set it to what the thread now says.", owner=owner, state=True, hard=hard_step)
            elif sent:
                cond("overdue_step", d, at, f"{Step}, and we emailed them {sent:%b %d}.", "Mark it done, or set a new date.", owner=owner, state=True, hard=hard_step)
            else:
                cond("overdue_step", d, at, f"{Step}.", step_ask(d["next_step"]), owner=owner, state=True, hard=hard_step)

    def owner_of(c):
        return pick_owner(c["deal"], c["owner"], c["kind"], users, partner_people, rakesh_id)

    def v11_owner_of(c):   # what v11 did, kept only to list the tags v12 changes
        d = c["deal"]
        want_sdr = c["owner"] == "sdr" or (c["owner"] == "reply" and d["stage"] in EARLY)
        named = [p for p in ([d["sdr_id"], d["ae"]] if want_sdr else [d["ae"], d["sdr_id"]]) if p in users]
        return next((p for p in named if p not in partner_people and p != rakesh_id), None)

    rechecked: list = []   # [deal, kind, line, why it was dropped at posting time]
    def recheck(c):
        d = c["deal"]
        return stale_reason(c, d, last_signal(d)[0], stall, now, any(m["scheduled_at"] > now for m in live_meetings(d)))

    EVENT_ACTED = ("waiting", "meeting", "stage_back", "stage")   # the others stay while true, whatever has been logged since
    for c in conds:
        d, k = c["deal"], c["kind"]
        c["posts"] = False
        if c["drop"]:
            continue
        if c["state"] and k != "waiting" and k not in WEEKLY and d["stage"] not in ACTIVE_STATE_STAGES:
            c["drop"] = f"{nice(d['stage'])} is not an active stage for the daily stalled list"; continue
        c["who"], why = owner_of(c)
        if c["who"] is None and fallback: c["who"], why = {**fallback, "name": fallback["name"] + " (fallback)"}, None
        if c["who"] is None and c["kind"] == "mql_unworked" and why == "the deal has no owner":
            c["who"] = {"id": None, "name": "Unassigned leads"}   # the lead nobody owns is the very thing to report
        if c["who"] is None:
            c["drop"] = why; continue
        if k in EVENT_ACTED:
            acted_at = acted_after(d["id"], c["at"])
            due = add_business_hours(c["at"], WAIT_HOURS) if k == "waiting" else c["at"] + timedelta(minutes=cfg.delay) if k == "meeting" else c["at"]
            if acted_at is not None:
                c["drop"] = f"acted on {acted_at:%b %d} (a person's reply, activity or move)" if k != "waiting" else f"answered or acted on {acted_at:%b %d}"; continue
            if c["expires"] is not None and now > c["expires"]:
                c["drop"] = "the just-booked window has passed"; continue
            if due > now:
                c["drop"] = "waiting out the delay"; continue
        stale = recheck(c)
        if stale:
            c["drop"] = f"rechecked at posting time: {stale}"; rechecked.append([d["name"], nice(d["stage"]), c["text"], stale]); continue
        c["posts"] = True
    # Open Sales deals with something to say but no Sales owner to say it to: one short line for John, and a sheet for Data to fix ownership.
    # What v11 would have tagged to an SDR outside the SDR's stages: v12 no longer does; listed for Rakesh.
    sdr_tags_removed = [[c["deal"]["name"], nice(c["deal"]["stage"]), users[c["deal"]["sdr_id"]]["name"], c["kind"], (c.get("who") or {}).get("name", "(nobody: Sales owner needed)")]
                        for c in conds if c["deal"]["stage"] not in EARLY and c["deal"]["sdr_id"] in users
                        and v11_owner_of(c) == c["deal"]["sdr_id"] and c["deal"]["ae"] != c["deal"]["sdr_id"] and (c["posts"] or c["drop"] in NEEDS_OWNER_WHY)]
    needs_owner = {}
    for c in conds:
        if c["drop"] in NEEDS_OWNER_WHY and c["kind"] not in WEEKLY and (c["state"] or c["kind"] in EVENT_ACTED):
            needs_owner.setdefault(c["deal"]["id"], c)

    # One line per deal inside each tier: the most severe thing, then the rest in a few words, under the person who owns that thing.
    order = list(LABEL)
    name_count: dict = {}
    for d0 in deals.values(): name_count[(d0["name"] or "").strip().lower()] = name_count.get((d0["name"] or "").strip().lower(), 0) + 1
    def label(deal):   # two deals with one name (Vertex / vertex) show their stage so they can be told apart
        return f"{deal['name']} ({nice(deal['stage'])})" if name_count.get((deal["name"] or "").strip().lower(), 0) > 1 else deal["name"]
    def link(deal): return f"{cfg.crm_url.rstrip('/')}/deals/{deal['id']}"
    def line(x, tag=False):
        also = f" Also: {'; '.join(x['others'])}." if x["others"] else ""
        return " ".join(f"- {'@' + x['owner'] + ' ' if tag else ''}{label(x['deal'])}: {x['primary']['text']} {x['primary']['needed']}{also} {link(x['deal'])}".split())
    def tier(select):
        by_deal: dict = {}
        for c in conds:
            if c["posts"] and select(c): by_deal.setdefault(c["deal"]["id"], []).append(c)
        out = []
        for cs in by_deal.values():
            cs.sort(key=lambda c: order.index(c["kind"]))
            primary = cs[0]
            out.append(dict(owner=primary["who"]["name"], deal=primary["deal"], primary=primary, all=cs,
                            others=list(dict.fromkeys(ALSO[c["kind"]] for c in cs[1:] if c["kind"] != primary["kind"]))))
        return out
    waiting = sorted(tier(lambda c: c["kind"] == "waiting"), key=lambda x: x["primary"]["at"])
    stalled = tier(lambda c: c["state"] and c["kind"] in STATE_KINDS)
    told = tier(lambda c: not c["state"] and c["kind"] not in WEEKLY)
    weekly: dict[str, list] = {}
    for c in conds:
        if c["posts"] and c["kind"] in WEEKLY: weekly.setdefault(c["who"]["name"], []).append(c)
    shown_in_post: dict = {}   # deal id -> where it shows (recorded for the stalled-day version, the fullest)
    count_log: list = []       # (tier, person, header count, shown, in "and N more")

    def render(stalled_day: bool, record: bool) -> str:
        """The daily post. Waiting on you and new events go every day; STALLED DEALS only on Tuesday and Friday mornings (Pacific), and the
        escalation to John for stalled states is judged then too."""
        post: list[str] = []
        def blocks(items, heading, where):
            if not items: return
            post.append(f"\n{heading} ({plural(len(items), 'deal')})")
            by_person: dict[str, list] = {}
            for x in items: by_person.setdefault(x["owner"], []).append(x)
            for who, xs in sorted(by_person.items()):
                xs.sort(key=lambda x: (order.index(x["primary"]["kind"]), x["primary"]["at"]))
                shown, rest = xs[:SHOWN], xs[SHOWN:]
                if record: count_log.append((where, who, len(xs), len(shown), len(rest)))
                post.append(f"@{who} ({len(xs)})")   # every line this person has in this tier: those shown plus those in "and N more"
                post.extend(line(x) for x in shown)
                if record:
                    for x in shown: shown_in_post.setdefault(x["deal"]["id"], []).append(f"a line ({where})")
                if rest:   # the tail is one grouped line per kind ("12 deals with no activity: ..."), not a long list of lines
                    by_kind: dict[str, list] = {}
                    for x in rest: by_kind.setdefault(x["primary"]["kind"], []).append(x)
                    for kind_, group in sorted(by_kind.items(), key=lambda kv: order.index(kv[0])):
                        names = [label(x["deal"]) for x in group]
                        post.append(f"- {plural(len(group), 'more deal')} with {ALSO[kind_]}: {'; '.join(names[:12])}{'...' if len(names) > 12 else ''}. {cfg.crm_url.rstrip('/')}/my-day")
                    if record:
                        for x in rest: shown_in_post.setdefault(x["deal"]["id"], []).append(f"{who}'s grouped lines ({where}) - 'and N more'")
        if waiting:   # first: a client who has written and had no reply, oldest first, never cut short
            post.append(f"\nCLIENT WAITING ON YOU ({len(waiting)})")
            post.extend(line(x, tag=True) + f" Waiting since {pt(x['primary']['at'])}." for x in waiting)
            if record:
                for x in waiting: shown_in_post.setdefault(x["deal"]["id"], []).append("a line at the top")
        if stalled_day: blocks(stalled, "STALLED DEALS", "stalled")
        blocks(told, "NEW EVENTS, told once", "event")
        # John: a client waiting 8 business hours, and on Tuesday and Friday the active-stage states past a hard limit. Never events.
        john_items = [x for x in waiting if add_business_hours(x["primary"]["at"], ESCALATE_JOHN["waiting"]) <= now and x["primary"]["who"].get("id") != john_id]
        if stalled_day:
            john_items += [x for x in stalled if any(c["hard"] for c in x["all"]) and x["primary"]["who"].get("id") != john_id]
        john_items.sort(key=lambda x: x["primary"]["at"])
        if john_items:
            kinds = {}
            for x in john_items:
                hard = next((c for c in x["all"] if c["hard"]), x["primary"])
                kinds[ALSO[hard["kind"]]] = kinds.get(ALSO[hard["kind"]], 0) + 1
            names = [f"{label(x['deal'])} ({x['owner']})" for x in john_items]
            post.append(f"\n@John: {plural(len(john_items), 'deal')} past the limit and not acted on ({', '.join(f'{n} {k}' for k, n in kinds.items())}). Oldest: {'; '.join(names[:SHOWN])}"
                        f"{f' and {len(names) - SHOWN} more' if len(names) > SHOWN else ''}. {cfg.crm_url.rstrip('/')}/day-review")
        if stalled_day and needs_owner:
            names = [label(c["deal"]) for c in needs_owner.values()]
            post.append(f"\n@John: {plural(len(names), 'Sales deal has', 'Sales deals have')} a problem but no Sales owner to tell: {'; '.join(names[:8])}{'...' if len(names) > 8 else ''}. Set a Sales owner.")
        if stalled_day and date_fixes:
            fixes = [label(d) for d in date_fixes.values()]
            post.append(f"\n@John: data fix needed, close date year looks wrong on {plural(len(fixes), 'deal')}: {'; '.join(fixes[:8])}{'...' if len(fixes) > 8 else ''}.")
        head = (f"Deals needing you, {now_pt:%a %b %d}: {len(waiting)} waiting on you, {len(stalled)} stalled, {len(told)} new events" if stalled_day else
                f"Deals needing you, {now_pt:%a %b %d}: {len(waiting)} waiting on you, {len(told)} new events. Stalled deals next on Tuesday and Friday.")
        return "\n".join([head, *post])

    def weekly_text() -> str | None:
        """The Monday clean-up, its own post: Reprospect idle, MQL not worked, unassigned leads, and for John the accounts with two open deals and no label."""
        lines = [f"Weekly clean-up, Reprospect and MQL leads ({plural(sum(len(v) for v in weekly.values()), 'deal')})"]
        for who, cs in sorted(weekly.items()):
            counts: dict = {}
            for c in cs: counts[ALSO[c["kind"]]] = counts.get(ALSO[c["kind"]], 0) + 1
            lines.append(f"- @{who}: {', '.join(f'{n} {k}' for k, n in counts.items())}. {'; '.join(label(c['deal']) for c in cs[:8])}{'...' if len(cs) > 8 else ''}. {cfg.crm_url.rstrip('/')}/deals")
        if duplicates:   # for John: not a thing the rep can fix
            lines.append(f"- @John: {plural(len(duplicates), 'account has', 'accounts have')} two or more open Sales deals and no separate label (check for duplicates): {'; '.join(g[0] for g in duplicates[:10])}{'...' if len(duplicates) > 10 else ''}.")
        return "\n".join(lines) if (weekly or duplicates) else None

    open_by_company: dict = {}
    for d0 in deals.values():
        if d0["company_id"] and d0["stage"] not in CLOSED and not d0.get("separate_label"): open_by_company.setdefault(d0["company_id"], []).append(d0)
    duplicates = [[(g[0]["name"] or ""), len(g)] for g in open_by_company.values() if len(g) > 1 and not any(k in (g[0]["name"] or "").lower() for k in cfg.separate_ok)]
    return Outcome(
        conds=conds, render=lambda stalled_day: render(stalled_day, False), weekly=weekly_text(), waiting=waiting, stalled=stalled, told=told, needs_owner=list(needs_owner.values()),
        date_fixes=list(date_fixes.values()), duplicates=duplicates, rechecked=rechecked, replies_read=replies_read, replies_kept=replies_kept,
    )
