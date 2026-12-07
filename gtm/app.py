"""Composition root: wires every gtm module under /api/v2."""
from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from gtm.modules.access.api import router as access_router
from gtm.modules.accounts.api import router as accounts_router
from gtm.modules.accounts.rep_not_a_fit_api import router as rep_not_a_fit_router
from gtm.modules.accounts.excluded_api import router as excluded_router
from gtm.modules.partner_accounts.api import router as partner_accounts_router
from gtm.modules.rep_tags.api import router as rep_tags_router
from gtm.modules.adoption.api import router as adoption_router
from gtm.modules.admin.api import router as admin_router
from gtm.modules.alerts.api import router as alerts_router
from gtm.modules.analytics.api import router as analytics_router
from gtm.modules.analytics.partner_close_date_api import router as partner_close_date_router
from gtm.modules.ownershiphealth.api import router as ownership_health_router
from gtm.modules.salesreview.api import router as sales_review_router
from gtm.modules.assistant.api import router as assistant_router
from gtm.modules.client_facts.api import router as client_facts_router
from gtm.modules.author_voice.api import check_router as byline_check_router
from gtm.modules.author_voice.api import router as author_voice_router
from gtm.modules.competitor_claims.api import router as competitor_claims_router
from gtm.modules.calling.api import router as calling_router
from gtm.modules.calls.api import router as calls_router
from gtm.modules.linkedin_history.api import router as linkedin_history_router
from gtm.modules.deals.api import router as deals_router
from gtm.modules.extension.api import router as extension_router
from gtm.modules.feedback.agent_api import router as feedback_agent_router
from gtm.modules.feedback.api import router as feedback_router
from gtm.modules.inbox.api import router as inbox_router
from gtm.modules.intake.api import router as intake_router
from gtm.modules.intake.feeds_api import router as lead_feeds_router
from gtm.modules.events.accounts_api import router as event_accounts_router
from gtm.modules.events.passes_api import router as event_passes_router
from gtm.modules.events.api import router as events_router
from gtm.modules.events.logistics_api import inventory_router as event_goodies_router, router as event_logistics_router
from gtm.modules.events.during_api import router as events_during_router
from gtm.modules.intent.api import router as intent_router
from gtm.modules.knowledge.api import router as knowledge_router
from gtm.modules.library.api import router as library_router
from gtm.modules.mailboxes.api import router as mailboxes_router
from gtm.modules.marketing.api import router as marketing_router
from gtm.modules.marketing_abm.api import router as marketing_abm_router
from gtm.modules.marketing_ads.api import router as marketing_ads_router
from gtm.modules.marketing_backlog.api import router as marketing_backlog_router
from gtm.modules.marketing_assets.api import router as marketing_assets_router
from gtm.modules.marketing_goals.api import router as marketing_goals_router
from gtm.modules.marketing_plan.api import router as marketing_plan_router
from gtm.modules.marketing_plan.workflows_api import router as marketing_workflows_router
from gtm.modules.marketing_plan.workflows_limits_api import router as marketing_workflow_limits_router
from gtm.modules.marketing_plan.agent_defaults_api import router as marketing_agent_defaults_router
from gtm.modules.marketing_plan.workflows_brevo_api import router as marketing_workflow_brevo_router
from gtm.modules.marketing_plan.workflows_spend_cap_api import router as marketing_workflow_spend_cap_router
from gtm.modules.marketing_plan.attention import router as marketing_attention_router
from gtm.modules.marketing_review.api import router as marketing_review_router
from gtm.modules.marketing_briefs.api import router as marketing_briefs_router
from gtm.modules.marketing_briefs.ads_api import router as marketing_ad_steps_router
from gtm.modules.marketing_briefs.budget_api import router as marketing_budget_router
from gtm.modules.marketing_briefs.campaign_api import router as marketing_campaigns_router
from gtm.modules.marketing_gaps.api import router as marketing_gaps_router
from gtm.modules.google_sync.api import router as google_sync_router
from gtm.modules.marketing_connections.api import router as marketing_connections_router
from gtm.modules.tool_sync.api import router as tool_sync_router
from gtm.modules.tool_sync.oauth_api import router as tool_oauth_router
from gtm.modules.me.api import router as me_router
from gtm.modules.meddpicc.api import router as meddpicc_router
from gtm.modules.meetings.api import router as meetings_router
from gtm.modules.myday.api import router as myday_router
from gtm.modules.myday.marketing import router as marketing_my_day_router
from gtm.modules.plan.api import router as plan_router
from gtm.modules.enrichment.api import router as enrichment_router
from gtm.modules.prospecting.api import router as prospecting_router
from gtm.modules.prospecting.people_api import router as people_router
from gtm.modules.prospects.api import router as prospects_router
from gtm.modules.prospects.contact_edits_api import router as contact_edits_router
from gtm.modules.reports.api import router as reports_router
from gtm.modules.linkedin_send.api import router as linkedin_send_router
from gtm.modules.linkedin_watch.api import router as linkedin_watch_router
from gtm.modules.faq.api import router as faq_router
from gtm.modules.faq_check.api import router as faq_check_router
from gtm.modules.outreach.api import router as outreach_router
from gtm.modules.outreach.rep_learning_api import router as rep_learning_router
from gtm.modules.outreach.writing_api import router as writing_rules_router
from gtm.modules.outreach.send_slots_api import router as send_slots_router
from gtm.modules.outreach.tone_api import router as reply_tone_router
from gtm.modules.outreach.domain_check_api import router as domain_check_router
from gtm.modules.migration.api import router as migration_router
from gtm.modules.partner_import.api import router as partner_import_router
from gtm.modules.migration.set_aside_api import router as review_later_router
from gtm.modules.outreach.deliveries_api import router as outreach_deliveries_router
from gtm.modules.outreach.inboxes_api import router as outreach_inboxes_router
from gtm.modules.outreach.pauses_api import router as outreach_pauses_router
from gtm.modules.prompts.api import router as prompts_router
from gtm.modules.prospect_runs.api import router as prospect_runs_router
from gtm.modules.prospect_runs.email_check_api import router as email_check_router
from gtm.modules.prospect_runs.re_enrich_api import router as re_enrich_router
from gtm.modules.sequences.api import router as sequences_router
from gtm.modules.dealcycle.api import router as deal_cycle_router
from gtm.modules.notifications.api import router as notifications_router
from gtm.modules.sales_library.api import router as sales_library_router
from gtm.modules.sourcing.api import router as sourcing_router
from gtm.modules.sourcing.backlog_api import router as sourcing_backlog_router
from gtm.modules.sourcing.connection_api import router as studio_connection_router
from gtm.modules.sourcing.import_api import router as sourcing_import_router
from gtm.modules.sourcing.review_api import router as sourcing_review_router
from gtm.modules.sourcing.sources_api import router as sourcing_sources_router
from gtm.modules.watchtower.api import router as watchtower_router
from gtm.modules.tasks.api import router as tasks_router
from gtm.modules.tasks.approvals import router as marketing_approvals_router
from gtm.modules.content.api import router as content_router
from gtm.modules.content_publish.api import router as content_publish_router
from gtm.modules.content.site_fix_api import router as content_site_fix_router
from gtm.modules.content_myday.api import router as content_myday_router
from gtm.modules.content_sequences.api import router as content_sequences_router
from gtm.modules.content_sequence_templates.api import router as content_sequence_templates_router
from gtm.modules.content_plan.api import router as content_plan_router
from gtm.modules.advocacy.api import router as advocacy_router
from gtm.modules.advocacy.api import settings_router as advocacy_settings_router
from gtm.modules.advocacy.asks_api import router as advocacy_asks_router
from gtm.modules.advocacy.review_ask_api import router as advocacy_review_ask_router
from gtm.modules.advocacy.reference_api import router as advocacy_reference_router
from gtm.modules.community_cards.api import router as community_cards_router
from gtm.modules.community_watch.api import router as community_watch_router
from gtm.modules.directories.api import router as directories_router
from gtm.modules.marketing_organic.api import router as marketing_organic_router
from gtm.modules.pe_partners.api import router as pe_partners_router
from gtm.modules.press_targets.api import router as press_targets_router
from gtm.modules.press_targets.mentions_api import router as press_mentions_router
from gtm.modules.lead_scoring.api import router as lead_scoring_router
from gtm.modules.marketing_budget.api import router as demand_budget_router
from gtm.modules.platform_sends.api import router as platform_sends_router
from gtm.modules.demand_overview.api import router as demand_overview_router
from gtm.modules.email_replies.api import events_router as email_events_router
from gtm.modules.email_replies.api import router as email_replies_router
from gtm.modules.share_kit.api import router as share_kit_router
from gtm.modules.expansion.api import router as expansion_router
from gtm.modules.tasks.marketing import router as marketing_tasks_router
from gtm.modules.team.api import router as team_router
from gtm.modules.training.api import router as training_router
from gtm.modules.timeline.api import router as timeline_router
from gtm.modules.timeline.campaign import router as campaign_timeline_router
from gtm.modules.timeline.rep import router as rep_timeline_router
from gtm.platform import errors, view_as, workspace
from gtm.platform.errors import API_PREFIX

MODULE_ROUTERS: tuple[APIRouter, ...] = (
    me_router,
    team_router,
    rep_not_a_fit_router,
    excluded_router,
    accounts_router,
    partner_accounts_router,
    contact_edits_router,
    prospects_router,
    deals_router,
    meddpicc_router,
    timeline_router,
    campaign_timeline_router,
    rep_timeline_router,
    calls_router,
    linkedin_history_router,
    calling_router,
    linkedin_send_router,
    outreach_router,
    writing_rules_router,
    rep_learning_router,
    faq_router,
    faq_check_router,
    send_slots_router,
    reply_tone_router,
    domain_check_router,
    outreach_deliveries_router,
    migration_router,
    partner_import_router,
    review_later_router,
    training_router,
    outreach_inboxes_router,
    outreach_pauses_router,
    prompts_router,
    studio_connection_router,
    prospect_runs_router,
    email_check_router,
    re_enrich_router,
    sequences_router,
    marketing_approvals_router,
    content_publish_router,  # /content-publish: before content_router so it is never read as a piece id
    content_site_fix_router,  # before content_router: /content-pieces/from-finding must not be read as /{piece_id}
    content_router,
    content_sequences_router,
    content_sequence_templates_router,
    content_plan_router,
    advocacy_router,
    advocacy_settings_router,
    advocacy_asks_router,
    advocacy_review_ask_router,
    advocacy_reference_router,
    community_cards_router,
    community_watch_router,
    directories_router,
    pe_partners_router,
    marketing_organic_router,
    press_mentions_router,  # before press_targets_router: /press-targets/mentions must not read as a target id
    press_targets_router,
    share_kit_router,
    lead_scoring_router,
    demand_budget_router,
    platform_sends_router,
    demand_overview_router,
    email_replies_router,
    email_events_router,
    expansion_router,
    marketing_tasks_router,  # before tasks_router: /tasks/programs must not be read as a task id
    tasks_router,
    myday_router,
    marketing_my_day_router,
    meetings_router,
    prospecting_router,
    people_router,
    rep_tags_router,
    enrichment_router,
    sourcing_sources_router,
    marketing_router,
    marketing_abm_router,
    marketing_ads_router,
    marketing_backlog_router,
    marketing_assets_router,
    marketing_plan_router,
    marketing_goals_router,
    marketing_workflows_router,
    marketing_workflow_limits_router,
    marketing_workflow_spend_cap_router,
    marketing_workflow_brevo_router,
    marketing_agent_defaults_router,
    content_myday_router,
    marketing_review_router,
    marketing_attention_router,
    client_facts_router,
    competitor_claims_router,
    author_voice_router,
    byline_check_router,
    marketing_briefs_router,
    marketing_campaigns_router,
    marketing_budget_router,
    marketing_ad_steps_router,
    marketing_gaps_router,
    google_sync_router,
    tool_sync_router,
    marketing_connections_router,
    tool_oauth_router,
    analytics_router,
    partner_close_date_router,
    sales_review_router,
    ownership_health_router,
    admin_router,
    assistant_router,
    library_router,
    intake_router,
    lead_feeds_router,
    plan_router,
    inbox_router,
    feedback_agent_router,
    feedback_router,
    alerts_router,
    access_router,
    mailboxes_router,
    knowledge_router,
    reports_router,
    adoption_router,
    extension_router,
    sourcing_router,
    sourcing_review_router,
    sourcing_import_router,
    sourcing_backlog_router,
    intent_router,
    watchtower_router,
    linkedin_watch_router,
    events_during_router,
    events_router,
    event_logistics_router, event_goodies_router,
    event_accounts_router,
    event_passes_router,
    notifications_router, deal_cycle_router, sales_library_router,
)


def operation_id(route: APIRoute) -> str:
    # Route function names become the generated client's hook names
    # (get_me -> useGetMe), so they must be unique across modules.
    return route.name


def build_router() -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, generate_unique_id_function=operation_id)
    for module_router in MODULE_ROUTERS:
        router.include_router(module_router)
    return router


def mount(app: FastAPI) -> None:
    """Serve the gtm routes from an existing app (the legacy app, during the migration)."""
    if getattr(app.state, "gtm_mounted", False):
        return
    errors.install(app)
    workspace.install(app)
    view_as.install(app)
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
