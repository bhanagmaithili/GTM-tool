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

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
