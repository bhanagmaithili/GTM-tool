"""The deal alerts engine's readings: mail, owners, dates, what drops a line. Ported from the v14 mock's tests."""
import uuid
from datetime import datetime, timezone

from gtm.modules.dealalerts import core as m
NOW = datetime.now(timezone.utc).replace(tzinfo=None)


def mail(sender, *, event=None, source=None, body="", subject="Re: x"):
    return dict(type="email", source=source, event_type=event, email_from=sender, email_subject=subject, body=body)


def test_an_ask_in_our_own_outreach_is_never_a_client_ask():
    # Dyuthith: "Open to a 15-min chat on how this might play out for FPS?" went from an outreach domain, a sequence step, not the client.
    for sender in ("sdr@beaconli.co", "sdr@beaconli.com", "rep@beacon.li", "x@beaconai.co", "Rep <rep@BEACONLI.CO>"):
        assert not m.client_email(mail(sender, event="email_sent", body="Open to a 15-min chat on how this might play out for FPS?")), sender


def test_the_clients_reply_is_theirs_even_when_the_poller_wrote_our_address_on_it():
    assert m.client_email(mail("sdr@beaconli.co", event="reply_received"))
    assert m.client_email(mail("sdr@beaconli.co", source="email_reply"))
    assert m.client_email(mail("ana@acme.com"))
    assert not m.client_email(mail("news@email.vendor.example")) and not m.client_email(mail("ana@acme.com", event="email_opened")) and not m.client_email(mail(None))
    assert m.client_email(mail("rakesh+tp1@beacon.li"))  # a team member playing a buyer


def test_a_quoted_line_inside_the_clients_reply_is_not_their_ask():
    quoted = "Thanks, will look.\n\nOn Mon, Oct 12, 2026 at 9:00 AM Sam <sam@beaconli.co> wrote:\n> Open to a 15-min chat on how this might play out for FPS?"
    assert m.ask_of(quoted) is None and m.is_ack("Re: FPS", quoted)
    assert m.ask_of("Can you send the pricing by Friday?\n\n> Open to a chat?") == "Can you send the pricing by Friday?"


def test_business_hours_skip_the_weekend():
    friday_22_pt = datetime(2026, 11, 7, 6, 0)   # 22:00 PT Friday: two business hours left in the week
    assert m.add_business_hours(friday_22_pt, 4) == datetime(2026, 11, 9, 10, 0)   # Monday 02:00 PT


def test_an_overdue_step_asks_for_its_own_verb_and_never_a_bare_do_it():
    assert m.step_ask("Send revised pricing to Priya") == "Send revised pricing, or move its date."
    assert m.step_ask("Schedule demo with the VP").startswith("Schedule demo") and m.step_ask("Schedule demo with the VP").endswith(", or move its date.")
    assert m.step_ask("Demo scheduled with VP") == "Update or close the next step."
    assert m.step_ask("") == "Update or close the next step." and "Do it" not in m.step_ask("whatever")


def test_plurals_read_right():
    assert m.plural(1, "deal") == "1 deal" and m.plural(2, "deal") == "2 deals" and m.plural(1, "account has", "accounts have") == "1 account has" and m.plural(3, "account has", "accounts have") == "3 accounts have"


def _owners():
    ae, sdr, john = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    users = {ae: {"name": "Shahruk"}, sdr: {"name": "Mahesh"}, john: {"name": "John"}}
    return ae, sdr, users


def test_a_partnerships_ae_with_the_sdr_in_demo_done_tags_nobody_and_the_deal_needs_a_sales_owner():
    ae, sdr, users = _owners()
    for stage in ("demo_done", "commercial_negotiation"):   # Arisglobal, Vitaledge
        for owner in ("ae", "sdr", "reply"):
            who, why = m.pick_owner({"stage": stage, "ae": ae, "sdr_id": sdr}, owner, "overdue_step", users, {ae}, None)
            assert who is None and why == "owned only by a Partnerships person" and why in m.NEEDS_OWNER_WHY


def test_an_sdr_alone_past_their_stages_is_not_tagged_and_the_deal_needs_a_sales_owner():
    ae, sdr, users = _owners()
    who, why = m.pick_owner({"stage": "demo_done", "ae": None, "sdr_id": sdr}, "ae", "quiet", users, set(), None)
    assert who is None and why in m.NEEDS_OWNER_WHY


def test_the_sdr_is_tagged_in_their_stages_for_what_they_own_and_the_ae_otherwise():
    ae, sdr, users = _owners()
    deal = {"stage": "demo_scheduled", "ae": ae, "sdr_id": sdr}
    assert m.pick_owner(deal, "sdr", "overdue_step", users, set(), None)[0]["name"] == "Mahesh"
    assert m.pick_owner(deal, "reply", "waiting", users, set(), None)[0]["name"] == "Mahesh"
    assert m.pick_owner(deal, "ae", "quiet", users, set(), None)[0]["name"] == "Shahruk"
    assert m.pick_owner({**deal, "ae": None}, "ae", "quiet", users, set(), None)[0]["name"] == "Mahesh"   # the SDR's stage and no AE
    assert m.pick_owner({**deal, "ae": ae}, "ae", "quiet", users, {ae}, None)[0]["name"] == "Mahesh"   # a Partnerships AE: the SDR still owns their own stage
    later = {**deal, "stage": "demo_done"}
    assert m.pick_owner(later, "sdr", "overdue_step", users, set(), None)[0]["name"] == "Shahruk"   # past their stages even their own step goes to the AE


def _act(deal, kind, when, subject="x", event=None, source=None, sender=None):
    return dict(deal_id=deal, type=kind, created_at=when, email_subject=subject, event_type=event, source=source, email_from=sender, body="")


def test_a_date_names_its_year_when_it_is_not_this_year():
    now = datetime(2026, 11, 10)
    assert m.day(datetime(2026, 11, 4), now) == "Nov 04"
    assert m.day(datetime(2025, 11, 4), now) == "Nov 04, 2025"   # Xeno: "371 days (last touch Nov 04)" can no longer read as a contradiction


def test_a_close_date_line_is_one_per_deal_and_drops_when_a_note_or_comment_came_after():
    deal = uuid.uuid4()
    slips = [dict(deal_id=deal, occurred_at=datetime(2026, 11, 1), t="2027-01-07"), dict(deal_id=deal, occurred_at=datetime(2026, 11, 5), t="2027-02-07"), dict(deal_id=deal, occurred_at=datetime(2026, 11, 8), t="2027-03-07")]
    assert m.latest_slips(slips)[deal]["t"] == "2027-03-07"   # HireVue: two lines for one deal, both stale: only the last move
    acts = [_act(deal, "email", datetime(2026, 11, 9)), _act(deal, "comment", datetime(2026, 11, 9, 14), source="manual"), _act(deal, "note", datetime(2026, 11, 9, 20), source="system")]
    assert m.note_after(acts, deal, datetime(2026, 11, 8)) == datetime(2026, 11, 9, 14)   # FIS - Integrity: the reason was written
    assert m.note_after([_act(deal, "note", datetime(2026, 11, 10), source="system")], deal, datetime(2026, 11, 8)) is None   # HireVue: a deal merge's own note is no reason
    assert m.note_after(acts, deal, datetime(2026, 11, 10)) is None


def test_an_overdue_step_with_a_later_thread_asks_to_confirm_and_a_booked_meeting_is_the_next_step():
    deal = uuid.uuid4()
    acts = [_act(deal, "email", datetime(2026, 10, 6), "Re: Highradius <> Beacon", "email_sent", sender="rep@beacon.li"), _act(deal, "email", datetime(2026, 10, 14), "Re: Daily Standup", sender="ana@acme.com"), _act(deal, "email", datetime(2026, 10, 15), "opened", "email_opened", sender="ana@acme.com"), _act(deal, "email", datetime(2026, 10, 16), "Chasing", sender="rep@beacon.li")]   # the last is our own chase (Iptor)
    found = m.thread_after(acts, deal, datetime(2026, 10, 5))
    assert found["email_subject"] == "Re: Daily Standup" and m.thread_after(acts, deal, datetime(2026, 10, 14)) is None


def test_every_line_is_rechecked_at_posting_time_and_dropped_with_its_reason_when_already_acted_on():
    now = datetime(2026, 11, 10)
    d = dict(stage="demo_done", next_step="x", next_step_due_at=datetime(2026, 11, 1), next_step_updated_at=None, close_date=None, stage_entered_at=datetime(2026, 8, 1))
    quiet = dict(kind="quiet", quoted=datetime(2026, 9, 2), state=True)
    assert "newer than the last touch" in m.stale_reason(quiet, d, datetime(2026, 11, 5), {}, now, False)   # Simployer, Xeno
    assert m.stale_reason(quiet, d, datetime(2026, 9, 2), {}, now, False) is None
    assert m.stale_reason(dict(kind="overdue_step", state=True), {**d, "next_step_updated_at": datetime(2026, 11, 5)}, now, {}, now, False)
    assert m.stale_reason(dict(kind="overdue_step", state=True), d, now, {}, now, False) is None
    assert m.stale_reason(dict(kind="behind", state=True), {**d, "stage_entered_at": datetime(2026, 11, 1)}, now, {"demo_done": 14}, now, False)
    assert m.stale_reason(dict(kind="no_next", state=True), d, now, {}, now, False) and m.stale_reason(dict(kind="no_next", state=True), {**d, "next_step": ""}, now, {}, now, True)


def test_only_notes_and_comments_a_person_wrote_count_and_the_day_review_dict_does_not_shadow_day():
    assert m.rep_wrote(_act(1, "comment", NOW, source="manual")) and m.rep_wrote(_act(1, "note", NOW, source="rep_sheet")) and m.rep_wrote(_act(1, "note", NOW, source="manual"))
    for src in ("system", "pre_meeting_automation", "clickup_import", "beacon_ai_auto", "system_task"): assert not m.rep_wrote(_act(1, "note", NOW, source=src)), src
    assert not m.rep_wrote(_act(1, "comment", NOW, source="clickup_import"))

