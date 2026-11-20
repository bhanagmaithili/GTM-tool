"""What a tool is, in code: its fields, how to test it, how to read one period, and when it is due. Adding a tool is one spec here and one fake in its test."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    secret: bool = False
    optional: bool = False  # not needed for the tool to be 'ready' (BeaconTrack's table choices); every other tool leaves it False


@dataclass(frozen=True)
class Site:
    """One site-wide number, written to the metric values (key, value, unit)."""

    key: str
    value: float
    unit: str | None = None


@dataclass(frozen=True)
class ToolSpec:
    tool: str
    label: str
    about: str
    fields: tuple[Field, ...]
    cadence: str  # "daily" or "weekly"
    make_client: Callable[[dict[str, str]], Any]
    test: Callable[[Any], Awaitable[str]]  # returns a short "working: ..." line; raises ToolError
    fetch: Callable[
        [Any, date], Awaitable[list[Site]]
    ]  # one period: for daily the day it is true for, for weekly the Monday of a finished week
    catch_up: bool = True  # False for a tool whose number is 'as of now' (a rolling snapshot): a missed day cannot be read back later, and filling it would be misleading
    # Optional: something besides numbers to bring in for the same period (Zoom: registrants and attendees as event leads). Runs inside the same
    # savepoint as the numbers, so a dry run undoes it; returns counts, shown beside the numbers.
    pull: Callable[[AsyncSession, Any, date], Awaitable[dict[str, Any]]] | None = None  # numeric counts, plus an optional "notes": list of plain sentences shown on the card
    # Optional: after Test connection, whether the token can also do what a later write needs, from what the sign-in already said (no extra call). Returns (can, plain sentence).
    scopes_check: Callable[[Any], tuple[bool | None, str]] | None = None
    csv_fallback: str = ""
    check: Callable[[dict[str, str]], None] | None = None  # runs on the values being saved (raises ToolError to refuse them), before anything is stored
    dry_days: tuple[int, ...] = ()  # how many days back a dry run may look (1 = the scheduled period); empty: the dry run reads exactly what a run reads
    keys: tuple[str, ...] = field(default=())

    @property
    def secret_names(self) -> list[str]:
        return [f.name for f in self.fields if f.secret]
