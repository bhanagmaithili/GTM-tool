"""Typed settings for gtm. Reads the same environment variables as the legacy app."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    environment: str = "development"
    # No defaults: a missing database URL or signing secret must stop the app
    # from starting rather than silently fall back to a guessable value.
    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"

    db_echo: bool = False

    # Prospecting providers. Without an Apollo key, non-production environments
    # use the labelled demo provider and production refuses prospecting calls.
    apollo_api_key: str | None = None
    # The team's shared mailbox (GMAIL_SHARED_INBOX): its domain counts as ours
    # when telling a rep's email from a buyer's.
    gmail_shared_inbox: str = ""
    # ENABLE_SYSTEM_TASKS, the legacy switch for auto-generated tasks. Off (as in
    # production): task lists show only the tasks people made, sequence steps included.
    enable_system_tasks: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # Where the app is, for links in emails (the legacy app reads the same name).
    frontend_url: str = "http://localhost:5173"

    # Claude, for Zippy (the legacy app reads the same two names).
    anthropic_api_key: str = ""
    claude_api_key: str = ""
    # ZIPPY_MODEL and ZIPPY_EFFORT: the model Zippy runs on and how hard it thinks
    # (low, medium, high). Measured live on 2026-10-27, Haiku 5.5 at medium matched
    # Sonnet 5.5 at low on deals, day plans and follow-ups at about a sixteenth of the
    # cost (≈ $0.003 an answer); the heavier starters (meeting debriefs) think one level harder.
    zippy_model: str = "claude-haiku-5-5"
    zippy_effort: str = "medium"
    # RESEARCH_MODEL, CALL_PREP_MODEL and MEETING_PREP_MODEL: the models account research and the call
    # and meeting preps run on (gtm.modules.research). Haiku 5.5 by default, for cost; any current Claude
    # model works, and Opus or Sonnet get the web tools' dynamic filtering and the refusal fallback.
    research_model: str = "claude-haiku-5-5"
    call_prep_model: str = "claude-haiku-5-5"
    meeting_prep_model: str = "claude-haiku-5-5"
    reply_tone_model: str = "claude-haiku-5-5"
    # FEEDBACK_READ_MODEL: the small read of new feedback, once an approver turns it on (gtm.modules.feedback.read).
    feedback_read_model: str = "claude-haiku-5-5"
    # MEDDPICC_READ_MODEL: Beacon AI's read of what a deal's notes back on each MEDDPICC item (gtm.modules.meddpicc.evidence).
    meddpicc_read_model: str = "claude-haiku-5-5"
    # FAQ_EXTRACT_MODEL: the small model that reads a call transcript for client questions, only while the FAQ model switch is on (gtm.modules.faq.model_extract).
    faq_extract_model: str = "claude-haiku-5-5"
    # TREG_TOKEN: a treg.to team token. Set, research and the preps search and read pages through treg
    # (gtm.integrations.treg) at the providers' per-call prices; unset, they use Anthropic's web tools ($10 per 1,000 searches).
    treg_token: str = ""
    # AI_WORKSPACE_LIMIT_USD: a ceiling on everyone's AI spend together per calendar month (Zippy, research, preps and
    # summaries). Unset means no ceiling; each person's own allowance (Settings → AI usage) applies either way.
    ai_workspace_limit_usd: float | None = None
    # The Drive knowledge index the legacy app builds (Qdrant + OpenAI embeddings).
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_collection: str = "beacon_knowledge"
    openai_api_key: str = ""
    openai_embed_model: str = "text-embedding-3-small"
    openai_embed_dims: int = 1536
    # The legacy app embeds with Azure OpenAI when its embedding deployment is set (or EMBEDDINGS_PROVIDER=azure).
    embeddings_provider: str = ""
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_api_version: str = "2024-12-01-preview"
    azure_openai_embed_deployment: str = ""
    azure_openai_embed_dims: int = 1536

    # Agent Studio (gtm.integrations.studio). Webhook addresses must be on this host. Its keys and the service token are kept in Settings, sealed.
    studio_external_base: str = "https://external.beacon.li"
    # Where a workflow's webhook may point. Studio's Triggers page gives edge.beacon.li addresses now.
    studio_webhook_bases: str = "https://edge.beacon.li,https://external.beacon.li"
    # Where agents post back. Empty: this app's own address.
    studio_results_url: str = ""
    # Off until Studio's research agents ask /api/v1/context/known-companies themselves: then a run carries its criteria only, not the lists of known companies.
    studio_known_lists_by_lookup: bool = False
    # Off: the 30-day cleanup of a deactivated rep's private tags deletes data, so it waits for Rakesh's typed word (14 Nov 2026). On: it marks and removes them.
    rep_tags_cleanup_enabled: bool = False
    # What Signado must send to /api/v1/signals/webhook/signado. Unset, that endpoint refuses everything.
    signado_webhook_secret: str = ""
    # Aircall, from the previous CRM version: the fallback until an admin connects it in Settings > Calling (spec 54.2).
    aircall_api_id: str = ""
    aircall_api_token: str = ""
    aircall_webhook_secret: str = ""
    # Google Chat. The webhook is the demos space's until someone pastes one in Settings → Notifications. Outside
    # production, only the spaces listed here hear anything. The base is what webhook addresses must start with.
    google_chat_webhook_url: str = ""
    ae_meeting_reminder_nonprod_chat_spaces: str = ""
    google_chat_base_url: str = "https://chat.googleapis.com"
    # Seals secrets at rest, as the classic app's OAuth tokens are.
    token_encryption_key: str = ""
    # Outreach inboxes connect through Google with their own redirect, which has to be registered on the OAuth client.
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    outreach_oauth_redirect_uri: str = "http://localhost:8000/api/v2/outreach/inboxes/callback"
    # Connect Reddit (Settings > Integrations > Reddit Ads): register exactly this address on the Reddit app.
    reddit_oauth_redirect_uri: str = "http://localhost:8000/api/v2/oauth/reddit/callback"
    google_oauth_base: str = "https://accounts.google.com"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    gmail_api_base: str = "https://gmail.googleapis.com"
    heyreach_api_base: str = "https://api.heyreach.io/api/public"
    # Outside production, the only people outreach may reach: addresses, or @domains.
    outreach_nonprod_recipients: str = ""
    # Staging runs on a copy of production's settings, so scheduled research only runs elsewhere when this says so.
    sourcing_enable_nonprod_schedule: bool = False

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
