#!/usr/bin/env python3
"""Seed the Demand gen screens with demo people so every page has something to show.

Makes: accounts and leads from every channel (paid, organic, events, email, Sales-sourced), their email and website activity, deals at Demo done / POC agreed / Closed won,
LinkedIn and Reddit spend uploads, a monthly budget and two budget requests, email replies of every kind, scores for all of them, one push to sales and the morning send batch.

Everything it makes carries the marker ``demo-seed.test`` (a domain) or the name "SEED ", so ``--remove`` takes it all out again.

Usage (the image excludes scripts/, so the script is piped in):
    kubectl -n gtm exec -i <backend-pod> -- env PYTHONPATH=/app python - --commit < scripts/seed/demand_gen_demo.py
Without --commit it does everything and rolls back, so nothing is kept.
Re-run safety: it refuses to run while its people exist; run with --remove first.
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, text

from gtm.modules.deals.models import StageHistoryRecord
from gtm.modules.email_replies import service as replies
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Activity
from gtm.modules.lead_scoring import service as scoring
from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_budget import service as budget
from gtm.modules.platform_sends import service as sends
from gtm.platform.auth import Actor
from gtm.platform.db import get_session_factory
from gtm.platform.identity import UserRecord

MARK = "demo-seed.test"
FIT = dict(title="VP Professional Services", employees=2000, arr=800_000_000, lead_type="demo_request")
MID = dict(title="Director of Implementation", employees=500, arr=100_000_000, lead_type="content_download")
LOW = dict(title="Marketing Manager", employees=20, arr=None, lead_type="other")

GOOGLE = {"touch_channel": "Google Ads", "touch_group": "Paid", "gclid": "seed-g"}
LINKEDIN = {"touch_channel": "LinkedIn Ads", "touch_group": "Paid", "li_fat_id": "seed-li"}
REDDIT = {"touch_channel": "Reddit Ads", "touch_group": "Paid", "rdt_cid": "seed-rd"}
SEARCH = {"touch_channel": "Google", "touch_group": "Organic search"}
SOCIAL = {"touch_channel": "LinkedIn", "touch_group": "Organic social"}
EVENT = {"touch_channel": "CCO Summit", "touch_group": "Events"}
EMAIL = {"touch_channel": "Mass email", "touch_group": "Email"}
AI = {"touch_channel": "ChatGPT", "touch_group": "AI answers"}
DIRECT = {"touch_channel": "Direct", "touch_group": "Direct"}
SALES = {"touch_channel": "SDR email", "touch_group": "Email", "sourced_by": "sales"}

# (company, kind, attribution, days ago, activities as (kind, days ago), deal stage)
PEOPLE = [
    ("Medallia Demo", FIT, GOOGLE, 3, [("email_open", 3), ("pricing_page", 2)], "closed_won"),
    ("Clari Demo", FIT, LINKEDIN, 5, [("email_click", 4), ("case_study_page", 3)], "poc_agreed"),
    ("Highspot Demo", FIT, GOOGLE, 6, [("page_visit", 5)], "demo_done"),
    ("Gong Demo", FIT, LINKEDIN, 8, [("email_open", 7)], "demo_done"),
    ("Tractable Demo", MID, REDDIT, 9, [("email_open", 8), ("email_click", 8), ("page_visit", 7)], None),
    ("Skai Demo", MID, GOOGLE, 10, [("page_visit", 9)], None),
    ("Rocketlane Demo", MID, LINKEDIN, 12, [("email_open", 11)], None),
    ("Icertis Demo", MID, SEARCH, 12, [("page_visit", 11), ("pricing_page", 10)], None),
    ("Showpad Demo", MID, SOCIAL, 14, [("email_open", 13)], None),
    ("Seismic Demo", FIT, EVENT, 15, [("email_click", 14)], None),
    ("Mindtickle Demo", MID, EVENT, 16, [], None),
    ("Outreach Demo", FIT, EMAIL, 17, [("email_open", 16), ("email_click", 16)], None),
    ("Salesloft Demo", MID, EMAIL, 18, [("email_open", 17)], None),
    ("Gainsight Demo", MID, AI, 19, [("page_visit", 18)], None),
    ("Totango Demo", LOW, SEARCH, 20, [], None),
    ("Pendo Demo", LOW, DIRECT, 21, [], None),
    ("Amplitude Demo", LOW, REDDIT, 22, [], None),
    ("Zendesk Demo", LOW, GOOGLE, 23, [("email_open", 22)], None),
    ("Freshworks Demo", MID, LINKEDIN, 24, [], None),
    ("Workday Demo", FIT, SALES, 7, [("email_reply", 6), ("meeting_request", 6)], None),
    ("Okta Demo", MID, SALES, 11, [("email_reply", 10)], None),
    ("Students Demo", dict(title="Marketing intern", employees=5, arr=None, lead_type="other"), SEARCH, 4, [], "not_a_fit"),
]


def slug(company: str) -> str:
    return company.lower().replace(" ", "")


async def make_account(session, company: str, kind: dict) -> uuid.UUID:
    batch_id, account_id = uuid.uuid4(), uuid.uuid4()
    await session.execute(text("INSERT INTO sourcing_batches (id, filename, status, created_at, updated_at) VALUES (:id, 'demo-seed.csv', 'completed', now(), now())"), {"id": batch_id})
    values = {"id": account_id, "name": company, "domain": f"{slug(company)}.{MARK}", "sourcing_batch_id": batch_id, "email_cc_alias": f"account-{account_id.hex[:10]}", "industry": "Enterprise SaaS", "employee_count": kind["employees"], "arr_estimate": kind["arr"]}
    await session.execute(text(f"INSERT INTO companies ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})"), values)
    return account_id


async def make_deal(session, account_id: uuid.UUID, company: str, stage: str, now: datetime) -> None:
    deal_id = uuid.uuid4()
    value = {"closed_won": 60000, "poc_agreed": 40000, "demo_done": 30000}[stage]
    values = {"id": deal_id, "company_id": account_id, "name": f"{company} - Beacon", "stage": stage, "pipeline_type": "deal", "email_cc_alias": f"deal-{deal_id.hex[:12]}", "tags": [], "use_case": [], "value": value, "created_at": now, "updated_at": now}
    from sqlalchemy import insert

    from gtm.modules.deals.models import DealRecord

    await session.execute(insert(DealRecord).values(**values))
    steps = ["demo_done", "poc_agreed", "closed_won"]
    for number, to_stage in enumerate(steps[: steps.index(stage) + 1]):
        session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal_id, to_stage=to_stage, changed_at=now - timedelta(days=4 - number)))


async def seed(session, now: datetime) -> dict[str, int]:
    if await session.scalar(select(Lead.id).where(Lead.domain.like(f"%.{MARK}")).limit(1)):
        raise SystemExit("The demo people are already there. Run with --remove first.")
    users = list((await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.email))).all())
    if not users:
        raise SystemExit("No active users to attach the demo to.")
    writer = next((u for u in users if u.role == "marketing_head"), users[0])
    actor = Actor(user_id=writer.id, email=writer.email, name=writer.name, role=writer.role)
    made = {"leads": 0, "deals": 0}
    leads: dict[str, Lead] = {}
    for company, kind, attribution, days, activities, stage in PEOPLE:
        account_id = await make_account(session, company, kind)
        when = now - timedelta(days=days)
        lead = Lead(id=uuid.uuid4(), source="api", status="not_a_fit" if stage == "not_a_fit" else "pending", email=f"jo@{slug(company)}.{MARK}", first_name="Jo", last_name="Lee", company_name=company, domain=f"{slug(company)}.{MARK}", title=kind["title"],
                    account_id=account_id, raw={"lead_type": kind["lead_type"], "seed": "demand-gen"}, attribution=dict(attribution), received_at=when, is_test=False, form="Demo request" if kind["lead_type"] == "demo_request" else "Content download")
        session.add(lead)
        await session.flush()
        leads[company] = lead
        made["leads"] += 1
        for activity, ago in activities:
            session.add(Activity(id=uuid.uuid4(), lead_id=lead.id, at=now - timedelta(days=ago), kind=activity, summary=scoring.LOGGED[activity], detail={"ident": f"seed-{lead.id.hex[:6]}-{activity}-{ago}"}))
        if stage == "not_a_fit":
            session.add(Activity(id=uuid.uuid4(), lead_id=lead.id, at=when, kind="not_a_fit", summary="Company outside target market"))
        elif stage:
            await make_deal(session, account_id, company, stage, now)
            made["deals"] += 1
    await session.flush()

    # Spend: LinkedIn and Reddit uploads for the last two weeks, with campaign, ad group and ad.
    for platform, campaign, groups in (("linkedin", "USA_LI_TOFU_GENERIC_2026-11-10", [("Directors", "Ad A", 60), ("VPs", "Ad B", 45)]), ("reddit", "USA_RDT_TOFU_GENERIC_2026-11-12", [("Subreddit RevOps", "Ad C", 25)])):
        rows = [{"date": (now - timedelta(days=d)).date().isoformat(), "campaign": campaign, "ad_group": group, "ad": ad, "spend": str(spend + d), "currency": "USD", "impressions": 4000 + d * 10, "clicks": 60 + d, "conversions": 2 if d % 3 == 0 else 1}
                for d in range(1, 15) for group, ad, spend in groups]
        session.add(AdExportRecord(id=uuid.uuid4(), platform=platform, file_name=f"SEED {platform} export.csv", rows=rows, totals={}, status="stored", created_at=now))

    # Monthly budget, and two requests (one still a draft, one sent for review).
    month = now.strftime("%Y-%m")
    for channel, amount in (("LinkedIn Ads", 9000), ("Google Ads", 8000), ("Reddit Ads", 2500)):
        if await budget.line_amount(session, channel, month) == 0:
            await budget.set_line(session, channel, month, Decimal(amount), actor.user_id, now)
    draft = await budget.create(session, actor, "LinkedIn Ads", month, Decimal("11000"), "[seed] Directors audience converts well; add $2,000", now)
    sent = await budget.create(session, actor, "Google Ads", month, Decimal("6500"), "[seed] Pause two weak campaigns; lower the cap", now)
    try:
        await budget.submit(session, actor, sent, now, False)
    except Exception as error:  # a request needs the writer's own setting; leaving it a draft is fine
        print("  note: the second budget request stays a draft:", error)
    del draft

    # Email replies of every kind.
    mail = [
        ("mass", "Outreach Demo", "Re: Beacon for implementation teams", "Sure, does Thursday work?", {}),
        ("mass", "Salesloft Demo", "Re: Beacon for implementation teams", "What does pricing look like?", {}),
        ("abm", "Gainsight Demo", "Re: A note for Gainsight", "Not a priority for us right now.", {}),
        ("mass", "Totango Demo", "Re: Beacon news", "Please remove me from your list.", {}),
        ("abm", "Showpad Demo", "Re: A note for Showpad", "Reach out in Q2 please.", {}),
        ("sdr", "Okta Demo", "Re: Quick question", "Talk to our VP Delivery instead, Priya Shah.", {}),
        ("mass", "Pendo Demo", "Automatic reply: Out of office", "I am away until 14 Dec with limited access to email.", {"Auto-Submitted": "auto-replied"}),
    ]
    for number, (mailbox, company, subject, body, headers) in enumerate(mail):
        await replies.record(session, mailbox_kind=mailbox, owner_id=actor.user_id, message_id=f"seed-reply-{number}@{MARK}", thread_id=f"seed-thread-{number}", sender=leads[company].email, subject=subject, answered_subject=subject.removeprefix("Re: "), headers=headers, text=body, received_at=now - timedelta(days=1, hours=number), now=now)
    await replies.record(session, mailbox_kind="mass", owner_id=actor.user_id, message_id=f"seed-bounce@{MARK}", thread_id="seed-thread-b", sender="mailer-daemon@googlemail.com", subject="Delivery Status Notification (Failure)", answered_subject="Beacon news", headers={}, text=f"550 5.1.1 The email account that you tried to reach does not exist: unknown@{slug('Zendesk Demo')}.{MARK}", received_at=now - timedelta(hours=5), now=now, is_bounce_report=True)

    made["scored"] = await scoring.score_recent(session, now)
    pushed = leads["Tractable Demo"]
    try:
        await scoring.push_to_sales(session, pushed.id, "Engaging with us: two webinars and a newsletter reply", actor.user_id, now)
    except Exception as error:
        print("  note: no push made:", error)
    made["send_rows"] = await sends.build(session, now)
    return made


async def remove(session) -> dict[str, int]:
    like = f"%.{MARK}"
    lead_ids = "(SELECT id FROM inbound_leads WHERE domain LIKE :like)"
    account_ids = "(SELECT id FROM companies WHERE domain LIKE :like)"
    gone: dict[str, int] = {}
    for label, sql in (
        ("platform events", f"DELETE FROM platform_events WHERE lead_id IN {lead_ids}"),
        ("email replies", "DELETE FROM email_replies WHERE from_email LIKE :like OR message_id LIKE :like OR message_id LIKE 'seed-%'"),
        ("score history", f"DELETE FROM lead_score_history WHERE lead_id IN {lead_ids}"),
        ("scores", f"DELETE FROM lead_scores WHERE lead_id IN {lead_ids}"),
        ("lead activity", f"DELETE FROM lead_activity WHERE lead_id IN {lead_ids}"),
        ("leads", "DELETE FROM inbound_leads WHERE domain LIKE :like"),
        ("stage history", f"DELETE FROM deal_stage_history WHERE deal_id IN (SELECT id FROM deals WHERE company_id IN {account_ids})"),
        ("deals", f"DELETE FROM deals WHERE company_id IN {account_ids}"),
        ("accounts", "DELETE FROM companies WHERE domain LIKE :like"),
        ("sourcing batches", "DELETE FROM sourcing_batches WHERE filename = 'demo-seed.csv'"),
        ("ad uploads", "DELETE FROM ad_exports WHERE file_name LIKE 'SEED %'"),
        ("budget comments", "DELETE FROM budget_comments WHERE request_id IN (SELECT id FROM budget_requests WHERE reason LIKE '[seed]%')"),
        ("budget requests", "DELETE FROM budget_requests WHERE reason LIKE '[seed]%'"),
    ):
        gone[label] = (await session.execute(text(sql), {"like": like})).rowcount or 0
    return gone


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", action="store_true", help="keep the changes (without it, everything is rolled back)")
    parser.add_argument("--remove", action="store_true", help="take the demo people out again")
    args = parser.parse_args()
    now = datetime.utcnow()
    async with get_session_factory()() as session:
        result = await (remove(session) if args.remove else seed(session, now))
        print(result)
        if args.commit:
            await session.commit()
            print("Done: kept.")
        else:
            await session.rollback()
            print("Dry run: rolled back, nothing kept. Add --commit to keep.")


if __name__ == "__main__":
    asyncio.run(main())
