"""R2.1: every kind the CRM puts on the bell opens something, from the payload its producer really writes."""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest

from gtm.modules.inbox import links
from gtm.modules.inbox.kinds import AUDITED, KINDS
from gtm.modules.inbox.service import RECORD_KEYS
from sqlalchemy import text

from tests.gtm.factories import bearer, insert_row, make_user, token_for

D, C, A, M, E, U = (str(uuid.UUID(int=n)) for n in range(1, 7))  # fixed, so every xdist worker collects the same ids


def _ref(payload):
    for key, kind, path in RECORD_KEYS:
        if payload.get(key):
            return kind, uuid.UUID(payload[key]), path
    return None


def row(kind, payload=None, **more):
    return SimpleNamespace(id=uuid.uuid4(), type=kind, action_payload=payload, workspace=more.pop("workspace", "sales"), dedup_key=more.pop("dedup_key", None), title=more.pop("title", None))


# kind: (the payload its producer writes today, the path it must open). One row per kind in KINDS and AUDITED (checked below).
PRODUCERS = {
    "marketing_assignment_untouched": ({"company_id": A, "url": f"/accounts/{A}"}, f"/accounts/{A}"),  # app/services/marketing_assignment_reminders.py
    "lead_pickup_overdue": ({"url": "/marketing-dashboard?view=unassigned", "count": 2, "total": 3}, links.UNASSIGNED_LEADS),  # gtm/modules/intake/unassigned_notice.py
    "prospect_followup_due": ({"contact_id": C, "url": f"/prospects/{C}"}, f"/prospects/{C}"),
    "salesnav_calibration": ({"url": "/settings/agents"}, "/settings/agents"),
    "event_pre_alert": ({"url": f"/events/{E}"}, f"/events/{E}"),  # app/tasks/sourcing.py
    "next_step_due": ({"deal_id": D, "url": f"/deals/{D}"}, f"/deals/{D}"),
    "account_nudge": ({"company_id": A}, f"/accounts/{A}"),  # gtm/modules/accounts/nudge.py
    "meeting_booked_suggest_deal": ({"contact_id": C, "company_id": None, "deal_id": None, "mode": "create"}, f"/prospects/{C}"),
    "lead_waiting": ({"url": "/marketing-inbound/inbox"}, "/marketing-inbound"),  # gtm/modules/alerts/evaluate.py
    "approval_waiting": ({"url": f"/events/{E}"}, f"/events/{E}"),
    "checklist_overdue": ({"url": f"/events/{E}"}, f"/events/{E}"),
    "goodies_shortfall": ({"url": f"/events/{E}"}, f"/events/{E}"),
    "first_meeting_unmarked": ({"meeting_id": M}, f"/meetings/{M}"),
    "meeting_follow_up_missing": ({"deal_id": D}, f"/deals/{D}?tab=cycle"),
    "deal_review_due": ({"deal_id": D}, f"/deals/{D}"),
    "pipeline_coverage_low": ({"url": f"/plan/people/{U}"}, f"/plan/people/{U}"),
    "sdr_behind_pace": ({"url": f"/plan/people/{U}"}, f"/plan/people/{U}"),
    "plan_watch": ({"url": f"/plan/people/{U}"}, f"/plan/people/{U}"),
    "team_activity_drop": ({"url": "/sales-analytics"}, "/sales-analytics"),
    "event_accounts_unowned": ({"url": f"/events/{E}"}, f"/events/{E}"),
    "event_accounts_review": ({"url": f"/events/{E}?tab=accounts", "event_id": E, "count": 2}, f"/events/{E}?tab=accounts"),
    "event_hot_lead": ({"url": f"/events/{E}?tab=leads", "event_id": E, "lead_id": A}, f"/events/{E}?tab=leads"),
    "reply_received": ({"contact_id": C, "url": f"/prospects/{C}?tab=activity"}, f"/prospects/{C}"),
    "deal_brief_ready": ({"deal_id": D, "meeting_id": M}, f"/meetings/{M}"),
    "deal_cycle_reminder": ({"deal_id": D}, f"/deals/{D}?tab=cycle"),
    "account_moved_side": ({"url": f"/accounts/{A}"}, f"/accounts/{A}"),  # gtm/modules/sourcing/move_sides.py
    "deal_notes_missing": ({"deal_id": D}, f"/deals/{D}?tab=cycle"),
    "deal_pricing_approval": ({"deal_id": D}, f"/deals/{D}"),
    "deal_update_asked": ({"deal_id": D}, f"/deals/{D}"),
    "deal_update_answered": ({"deal_id": D}, f"/deals/{D}"),
    "meddpicc_behind": ({"deal_id": D}, f"/deals/{D}?tab=meddpicc"),
    "meddpicc_pending": ({"deal_id": D}, f"/deals/{D}?tab=meddpicc&pending=1"),
    "meddpicc_request": ({"deal_id": D}, f"/deals/{D}?tab=meddpicc"),
    "reference_request": ({"url": "/reference-requests"}, "/reference-requests"),
    "meddpicc_request_answered": ({"deal_id": D}, f"/deals/{D}?tab=meddpicc"),
    "feedback_received": ({"url": "/feedback"}, "/feedback"),
    "feedback_needs_you": ({"url": "/feedback?tab=ready", "feedback_id": A}, "/feedback?tab=ready"),
    "pause_sent_back": ({"url": "/review-send", "batch_id": A, "contact_ids": [C]}, f"/review-send?people={C}"),
    "plan_milestone": ({"url": f"/plan/people/{U}"}, f"/plan/people/{U}"),
    "faq_suggestion": ({"url": "/settings/faqs?tab=suggestions"}, "/settings/faqs?tab=suggestions"),  # gtm/modules/faq/notify.py
    "records_added": ({"kind": "prospects", "count": 3, "actor": "A", "detail": None, "url": "/prospects"}, "/prospects"),
    "sourcing_assigned": ({"company_id": A, "url": f"/accounts/{A}"}, f"/accounts/{A}"),
    "signal_nudge": ({"company_id": A, "url": f"/accounts/{A}"}, f"/accounts/{A}"),
    "outreach_from_refused": ({"url": f"/review-send?draft={D}"}, f"/review-send?draft={D}"),
    "outreach_inbox_resumed": ({"url": "/settings/inboxes"}, "/settings/inboxes"),
    "ownership_health": ({"url": "/ownership-health"}, "/ownership-health"),
    "review_action": ({"url": "/my-day"}, "/my-day"),
    "linkedin_not_found": ({"url": f"/prospects/{C}"}, f"/prospects/{C}"),
    "watchtower_download": ({"url": "/settings/agents"}, "/settings/agents"),
    "meeting_no_ae": ({"url": f"/accounts/{A}"}, f"/accounts/{A}"),
    "piece_to_review": ({"piece_id": A}, f"/marketing/pieces?tab=review&piece={A}"),  # gtm/modules/content (branch C writes them)
    "piece_sent_back": ({"piece_id": A}, f"/marketing/pieces?tab=review&piece={A}"),
    "piece_comment": ({"piece_id": A}, f"/marketing/pieces?tab=review&piece={A}"),
    "piece_approved_make_live": ({"piece_id": A}, f"/marketing/pieces?tab=ready&piece={A}"),
    "theme_needed": ({"task_id": D}, f"/marketing/my-day?task={D}"),
    # Demand gen (gtm/modules/demand_nudges.py, gtm/modules/demand_inbox.py): each bell carries the exact page it opens.
    "pushed_by_marketing": ({"url": "/marketing-inbound"}, "/marketing-inbound"),
    "push_sent_back": ({"url": f"/marketing/workflows/lead-scoring?lead={A}"}, f"/marketing/workflows/lead-scoring?lead={A}"),
    "not_a_fit_waiting": ({"url": "/marketing/workflows/lead-scoring?tab=not-a-fit"}, "/marketing/workflows/lead-scoring?tab=not-a-fit"),
    "replies_to_sort": ({"url": "/marketing/workflows/lead-scoring?tab=replies"}, "/marketing/workflows/lead-scoring?tab=replies"),
    "interested_reply": ({"url": "/marketing/workflows/lead-scoring?tab=replies"}, "/marketing/workflows/lead-scoring?tab=replies"),
    "events_to_send": ({"url": "/marketing/workflows/send-to-platforms?platform=google_ads"}, "/marketing/workflows/send-to-platforms?platform=google_ads"),
    "events_failed": ({"url": "/marketing/workflows/send-to-platforms?platform=linkedin"}, "/marketing/workflows/send-to-platforms?platform=linkedin"),
    "budget_waiting": ({"url": f"/marketing/workflows/budget?request={A}&tab=to_review"}, f"/marketing/workflows/budget?request={A}&tab=to_review"),
    "budget_asked": ({"url": f"/marketing/workflows/budget?request={A}&tab=to_review"}, f"/marketing/workflows/budget?request={A}&tab=to_review"),
    "budget_sent_back": ({"url": f"/marketing/workflows/budget?request={A}&tab=sent_back"}, f"/marketing/workflows/budget?request={A}&tab=sent_back"),
    "budget_ready": ({"url": f"/marketing/workflows/budget?request={A}&tab=ready_to_do"}, f"/marketing/workflows/budget?request={A}&tab=ready_to_do"),
    "feedback_gap": ({"url": "/marketing/workflows/data-health?tab=feedback"}, "/marketing/workflows/data-health?tab=feedback"),
}


def test_every_kind_the_crm_sends_has_a_producer_row_here():
    assert set(PRODUCERS) == set(KINDS) | set(AUDITED)


@pytest.mark.parametrize("kind", sorted(PRODUCERS))
def test_each_producers_payload_opens_the_exact_thing(kind):
    payload, want = PRODUCERS[kind]
    assert links.link_for(row(kind, payload), _ref(payload)) == want


# Rows written before the producer carried a link: still something to open.
OLD_ROWS = [
    (row("ownership_health"), "/ownership-health"),
    (row("outreach_inbox_resumed"), "/settings/inboxes"),
    (row("outreach_from_refused"), "/settings/inboxes"),
    (row("watchtower_download"), "/settings/agents"),
    (row("linkedin_not_found"), "/review-send"),
    (row("review_action"), "/my-day"),
    (row("review_action", workspace="marketing"), "/marketing/my-day"),
    (row("records_added", {"kind": "accounts", "count": 2}), "/accounts"),
    (row("account_moved_side", dedup_key=f"account-left-partnerships:{A}:{U}:2026-11-01"), f"/accounts/{A}"),
    (row("meeting_no_ae", dedup_key=f"no-ae-post:{A}:2026-11-20"), f"/accounts/{A}"),
    (row("pause_sent_back", {"url": "/review-send", "batch_id": A}), "/review-send"),
    # Real kinds in production (Data, 19 Nov): old rows with no link at all, or the old dashboard address.
    (row("sourcing_assigned", {"company_id": A}), f"/accounts/{A}"),
    (row("sourcing_assigned", {}), "/accounts"),
    (row("records_added", {"count": 2}), None),
    (row("records_added", {"count": 2}, title="5 prospects added"), "/prospects"),
    (row("lead_pickup_overdue", {"url": "/marketing-dashboard"}), links.UNASSIGNED_LEADS),
    (row("lead_pickup_overdue", {"url": "/marketing-dashboard?view=unassigned"}), links.UNASSIGNED_LEADS),
    (row("meeting_no_ae", {"url": "/marketing-dashboard"}), "/marketing-dashboard"),
]


@pytest.mark.parametrize("item,want", OLD_ROWS)
def test_an_old_row_without_a_link_still_opens_its_page(item, want):
    assert links.link_for(item, _ref(item.action_payload or {})) == want


@pytest.mark.parametrize(
    "value,want",
    [("/deals/1", "/deals/1"), ("//evil.example", None), ("https://evil.example/x", None), ("javascript:alert(1)", None), ("/a\\b", None), ("deals/1", None), (None, None), (5, None)],
)
def test_only_a_path_inside_the_crm_is_opened(value, want):
    assert links.link_for(row("x_unknown", {"url": value}), None) == want
    assert links.link_for(row("x_unknown", {"href": value}), None) == want


def test_the_crms_own_address_is_cut_down_to_its_path(monkeypatch):
    monkeypatch.setattr(links, "get_settings", lambda: SimpleNamespace(frontend_url="https://crm.example.com"))
    assert links.safe_path("https://crm.example.com/events/1?tab=leads") == "/events/1?tab=leads"
    assert links.safe_path("https://other.example.com/events/1") is None


def test_a_row_with_nothing_to_open_has_no_link():
    assert links.link_for(row("x_unknown", {"count": 1}), None) is None
    assert links.link_for(row("x_unknown"), None) is None


async def test_a_pause_sent_back_before_people_rode_along_finds_them_by_batch(api, db_session):
    rep = await make_user(db_session, role="sdr")
    batch = uuid.uuid4()
    people = [uuid.uuid4(), uuid.uuid4()]
    await db_session.execute(text("SET LOCAL session_replication_role = replica"))  # the pauses point at enrollments this test does not need
    for person in people:
        await db_session.execute(
            text(
                "INSERT INTO campaign_pause (id, enrollment_id, contact_id, rep_user_id, reason, comment, batch_id, created_at) VALUES (:i, :e, :c, :r, 'other', 'x', :b, now())"
            ),
            {"i": uuid.uuid4(), "e": uuid.uuid4(), "c": person, "r": rep, "b": batch},
        )
    note = await insert_row(db_session, "notifications", user_id=rep, type="pause_sent_back", title="Annie pushed something back to you", action_payload=json.dumps({"url": "/review-send", "batch_id": str(batch)}))
    items = (await api.get("/api/v2/inbox?box=action", headers=bearer(token_for(rep, "sdr")))).json()["items"]
    link = next(i["link"] for i in items if i["id"] == str(note))
    assert link.startswith("/review-send?people=") and set(link.split("=")[1].split(",")) == {str(p) for p in people}


# Partnerships rows open the partner version of a mirrored page; a moved account opens what the recipient can open (the partner row of an
# account that moved to Sales is closed, so /partners/accounts/<id> does not load for it).
@pytest.mark.parametrize(
    "kind,payload,workspace,want",
    [
        ("deal_cycle_reminder", {"deal_id": D}, "partner", f"/partners/deals/{D}?tab=cycle"),
        ("deal_notes_missing", {"deal_id": D}, "partner", f"/partners/deals/{D}?tab=cycle"),
        ("deal_brief_ready", {"deal_id": D, "meeting_id": M}, "partner", f"/partners/meetings/{M}"),
        ("deal_cycle_reminder", {"deal_id": D}, "sales", f"/deals/{D}?tab=cycle"),
        ("account_nudge", {"company_id": A}, "partner", f"/accounts/{A}"),
        ("account_moved_side", {"url": f"/accounts/{A}"}, "partner", f"/accounts/{A}"),
        ("account_moved_side", {"url": f"/accounts/{A}"}, "sales", f"/accounts/{A}"),
        ("account_moved_side", {"company_id": A, "to_side": "sales"}, "partner", f"/accounts/{A}"),
        ("account_moved_side", {"company_id": A, "to_side": "partner"}, "partner", f"/partners/accounts/{A}"),
        ("account_moved_side", {"company_id": A, "to_side": "partner"}, "sales", f"/accounts/{A}"),
    ],
)
def test_the_link_follows_the_recipients_workspace(kind, payload, workspace, want):
    assert links.link_for(row(kind, payload, workspace=workspace), _ref(payload)) == want


def test_a_moved_account_with_no_company_has_nothing_to_open():
    assert links.link_for(row("account_moved_side", {}), None) is None


async def test_a_reply_row_for_a_recipient_with_no_role_still_gets_its_link(api, db_session):
    """The reply_received row's link does not depend on the recipient's role: a user whose role is empty gets the prospect link, no crash."""
    rep = await make_user(db_session, role="")
    contact = uuid.uuid4()
    payload = {"contact_id": str(contact), "url": f"/prospects/{contact}?tab=activity"}
    assert links.link_for(row("reply_received", payload), _ref(payload)) == f"/prospects/{contact}"
    note = await insert_row(db_session, "notifications", user_id=rep, type="reply_received", title="Dana replied", action_payload=json.dumps(payload))
    response = await api.get("/api/v2/inbox?box=action", headers=bearer(token_for(rep, "")))
    assert response.status_code == 200, response.text
    assert next(i["link"] for i in response.json()["items"] if i["id"] == str(note)) == f"/prospects/{contact}"


def test_the_marketing_kinds_are_labelled_action_kinds_that_open_a_marketing_route():
    from gtm.modules.inbox.kinds import MARKETING_KINDS, kind_of

    assert set(MARKETING_KINDS) == {"piece_to_review", "piece_sent_back", "piece_comment", "piece_approved_make_live", "theme_needed"}
    for kind in MARKETING_KINDS:
        assert kind in KINDS and kind_of(kind).label and kind_of(kind).box == "action"
        assert links.link_for(row(kind, workspace="marketing"), None) in ("/marketing/pieces?tab=review", "/marketing/my-day")  # no id: the page
        assert links.link_for(row(kind, {"piece_id": "nope", "task_id": "nope"}, workspace="marketing"), None) in ("/marketing/pieces?tab=review", "/marketing/my-day")
