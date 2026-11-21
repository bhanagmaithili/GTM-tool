"""What the Connections page shows. Names start with Connection so they stay unique in the OpenAPI document."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ConnectionCapability(BaseModel):
    key: str = Field(description="read, draft, schedule, post or live.")
    label: str
    available: bool = Field(description="The CRM can do this with this tool today. False is shown greyed.")


class ConnectionRow(BaseModel):
    key: str
    tool: str = Field(description="The tool's name.")
    kind: str = Field(description="source, destination or ads.")
    account: str | None = Field(None, description="The connected account, from saved non-secret values only (a site, a page or an ad account id).")
    account_name: str | None = Field(None, description="The name typed once on the tool's Settings card (no lookup is made). Null when none was typed.")
    status: str = Field(description="connected, needs_sign_in or not_connected.")
    note: str | None = Field(None, description="One plain line: why it is not connected, or what the last sync said.")
    last_sync: datetime | None = None
    used_by: list[str] = Field(default_factory=list, description="The plan channels that read from or write to it, matched by name.")
    capabilities: list[ConnectionCapability]


class ConnectionList(BaseModel):
    items: list[ConnectionRow]
