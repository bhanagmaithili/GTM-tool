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
    # Zippy's mailbox (ZIPPY_INBOX). Reps CC zippy+<account alias>@… so an email
    # from their own mailbox is logged against the account.
    zippy_inbox: str = "zippy@beacon.li"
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

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
