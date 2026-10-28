"""Composition root: wires every gtm module under /api/v2."""
from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from gtm.modules.access.api import router as access_router
from gtm.modules.accounts.api import router as accounts_router
from gtm.modules.admin.api import router as admin_router
from gtm.modules.alerts.api import router as alerts_router
from gtm.modules.analytics.api import router as analytics_router
from gtm.modules.assistant.api import router as assistant_router
from gtm.modules.calls.api import router as calls_router
from gtm.modules.deals.api import router as deals_router
from gtm.modules.inbox.api import router as inbox_router
from gtm.modules.intake.api import router as intake_router
from gtm.modules.knowledge.api import router as knowledge_router
from gtm.modules.library.api import router as library_router
from gtm.modules.mailboxes.api import router as mailboxes_router
from gtm.modules.marketing.api import router as marketing_router
from gtm.modules.me.api import router as me_router
from gtm.modules.meetings.api import router as meetings_router
from gtm.modules.myday.api import router as myday_router
from gtm.modules.outreach.api import router as outreach_router
from gtm.modules.plan.api import router as plan_router
from gtm.modules.prospecting.api import router as prospecting_router
from gtm.modules.prospecting.people_api import router as people_router
from gtm.modules.prospects.api import router as prospects_router
from gtm.modules.reports.api import router as reports_router
from gtm.modules.tasks.api import router as tasks_router
from gtm.modules.team.api import router as team_router
from gtm.modules.timeline.api import router as timeline_router
from gtm.platform import errors
from gtm.platform.scope import TeamOnly, WithinBook
from gtm.platform.errors import API_PREFIX

MODULE_ROUTERS: tuple[APIRouter, ...] = (
    me_router,
    team_router,
    accounts_router,
    prospects_router,
    deals_router,
    timeline_router,
    calls_router,
    outreach_router,
    tasks_router,
    myday_router,
    meetings_router,
    prospecting_router,
    people_router,
    marketing_router,
    analytics_router,
    admin_router,
    assistant_router,
    library_router,
    intake_router,
    plan_router,
    inbox_router,
    alerts_router,
    access_router,
    mailboxes_router,
    knowledge_router,
    reports_router,
)


# The agency isn't in-team (gtm.platform.scope): these areas are the team's alone, and everywhere else it reaches only
# the records in its book. Intake guards its own routes, since senders post leads there without signing in.
TEAM_ONLY_ROUTERS = (deals_router, analytics_router, marketing_router, plan_router, reports_router, prospecting_router, people_router,
                     alerts_router, assistant_router)  # fmt: skip
SELF_GUARDED = (intake_router,)


def operation_id(route: APIRoute) -> str:
    # Route function names become the generated client's hook names
    # (get_me -> useGetMe), so they must be unique across modules.
    return route.name


def build_router() -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, generate_unique_id_function=operation_id)
    for module_router in MODULE_ROUTERS:
        guard = [] if module_router in SELF_GUARDED else [TeamOnly if module_router in TEAM_ONLY_ROUTERS else WithinBook]
        router.include_router(module_router, dependencies=guard)
    return router


def mount(app: FastAPI) -> None:
    """Serve the gtm routes from an existing app (the legacy app, during the migration)."""
    if getattr(app.state, "gtm_mounted", False):
        return
    errors.install(app)
    app.include_router(build_router())
    app.state.gtm_mounted = True


def create_app() -> FastAPI:
    """An app with only the gtm routes, for tests and the OpenAPI contract."""
    app = FastAPI(
        title="Beacon GTM API",
        version="2",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    mount(app)
    return app
