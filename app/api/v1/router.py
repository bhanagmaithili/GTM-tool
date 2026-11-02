"""
Aggregates all v1 endpoint routers into a single router.

main.py includes this with prefix="/api/v1", so all routes are versioned
automatically. Adding v2 later means creating app/api/v2/router.py and
mounting it without touching any v1 files.
"""
from fastapi import APIRouter

# Kept alphabetical so a new endpoint module has one obvious insertion point and
# a duplicate is visible on sight. `knowledge` and `drive` were each listed twice
# here, and the second `drive` include below registered all 7 of its routes a
# second time.
from app.api.v1.endpoints import (
    account_sourcing,
    context,
    activities,
    admin_health,
    analytics,
    assignments,
    auth,
    call_recordings,
    companies,
    contacts,
    events,
    linkedin_leads,
    marketing,
    custom_demo,
    deals,
    drive,
    enrichment,
    global_search,
    intelligence,
    knowledge,
    knowledge_sources,
    meetings,
    notifications,
    outreach,
    performance,
    personal_email_sync,
    prospecting,
    push,
    reminders,
    sales_reports,
    sales_resources,
    settings,
    signals,
    linkedin_send,
    salesnav,
    sourcing,
    studio_results,
    tasks,
    tldv,
    webhooks,
    zippy,
    zippy_documents,
)

router = APIRouter()

router.include_router(auth.router)
router.include_router(admin_health.router)
router.include_router(assignments.router)
router.include_router(companies.router)
router.include_router(contacts.router)
router.include_router(events.router)
router.include_router(deals.router)
router.include_router(analytics.router)
router.include_router(performance.router)
router.include_router(activities.router)
router.include_router(enrichment.router)
router.include_router(global_search.router)
router.include_router(prospecting.router)
router.include_router(outreach.router)
router.include_router(intelligence.router)
router.include_router(signals.router)
router.include_router(tasks.router)
router.include_router(tldv.router)
router.include_router(meetings.router)
router.include_router(webhooks.router)
router.include_router(linkedin_leads.router)
router.include_router(custom_demo.router)
router.include_router(sales_resources.router)
router.include_router(sales_reports.router)
router.include_router(account_sourcing.router)
router.include_router(sourcing.router)
router.include_router(context.router)
router.include_router(studio_results.router)
router.include_router(salesnav.router)
router.include_router(linkedin_send.router)
router.include_router(settings.router)
router.include_router(personal_email_sync.router)
router.include_router(drive.router)
router.include_router(push.router)
router.include_router(reminders.router)
router.include_router(call_recordings.router)
router.include_router(notifications.router)
router.include_router(knowledge.router)
router.include_router(knowledge_sources.router)
router.include_router(zippy.router)
router.include_router(zippy_documents.router)
router.include_router(marketing.router)
