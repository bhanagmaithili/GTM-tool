"""Event settings the foundation adds to the events settings row (``event_sweeps``): the approval chain and the task switch. Both default off."""
from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import vocabulary as v
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import ROLES, UserRecord


async def get(session: AsyncSession) -> dict[str, Any]:
    stored = (await load_settings(session)).event_sweeps or {}
    return {key: stored.get(key, default) for key, default in v.SETTINGS_DEFAULTS.items()}


def chain_of(config: dict[str, Any], kind: str) -> list[dict[str, str]]:
    chain = (config.get("approval_chain") or {}).get(kind) or []
    return [step for step in chain if isinstance(step, dict) and (step.get("user_id") or step.get("role"))]


def mode_of(config: dict[str, Any], kind: str) -> str:
    mode = (config.get("approval_mode") or {}).get(kind)
    return mode if mode in v.APPROVAL_MODES else "sequence"


def lead_end_statuses_of(words: list[str]) -> list[str]:
    return lead_end_statuses({"lead_end_statuses": words})


def lead_end_statuses(config: dict[str, Any]) -> list[str]:
    """The words an event lead can end with: the admin's list, tidied, with "converted to deal" always there (only Convert to deal sets it)."""
    raw = config.get("lead_end_statuses")
    words = [" ".join(str(w).split()) for w in (raw if isinstance(raw, list) else v.LEAD_END_STATUSES)]
    out = list(dict.fromkeys(w for w in words if w and w.lower() != v.CONVERTED))
    return [v.CONVERTED, *out]


def clean_cost_limit(change: dict[str, Any]) -> dict[str, str] | None:
    """The cost-per-meeting limit as it is stored: {"amount": "1500", "currency": "USD"}, or None when there is no amount (the gate then says "not set")."""
    amount = change.get("amount")
    if amount is None or str(amount).strip() == "":
        return None
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        raise Unprocessable("The cost per meeting limit must be a number.") from None
    if not value.is_finite() or value <= 0 or value > Decimal("100000000"):
        raise Unprocessable("The cost per meeting limit must be more than zero.")
    currency = str(change.get("currency") or "USD").strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise Unprocessable("Give the currency as three letters, like USD.")
    return {"amount": format(value.quantize(Decimal("0.01")), "f"), "currency": currency}


def fit_thresholds(stored: dict[str, Any]) -> dict[str, int]:
    """The fit check's four thresholds from the settings row; a missing or odd value reads as its default."""
    out = {}
    for key in v.FIT_THRESHOLDS:
        value = stored.get(key)
        out[key] = value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else v.SETTINGS_DEFAULTS[key]
    return out


def clean_fit_thresholds(change: dict[str, int | None], current: dict[str, int]) -> dict[str, int]:
    """The thresholds after a change (a key not sent stays as it is): whole numbers of at least zero, and GO SMALL never asks for more than GO."""
    merged = dict(current)
    for key in v.FIT_THRESHOLDS:
        value = change.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 100000:
            raise Unprocessable("The fit thresholds are whole numbers, zero or more.")
        merged[key] = value
    if merged["fit_small_icp"] > merged["fit_go_icp"] or merged["fit_small_tier1"] > merged["fit_go_tier1"]:
        raise Unprocessable("Go small can't ask for more than Go: lower the Go small numbers or raise the Go ones.")
    return merged


async def save(session: AsyncSession, actor_id: uuid.UUID, *, approval_chain: dict[str, list[dict[str, str]]] | None, tasks_enabled: bool | None, now, lead_end_statuses: list[str] | None = None, approval_mode: dict[str, str] | None = None, approval_email_enabled: bool | None = None, approval_email_cc: list[uuid.UUID] | None = None, approval_email_reply_capture_enabled: bool | None = None, cost_per_meeting_limit: dict[str, Any] | None = None, fit_thresholds_change: dict[str, int | None] | None = None, post_review_reviewers: list[uuid.UUID] | None = None) -> dict[str, Any]:
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    if approval_chain is not None:
        clean: dict[str, list[dict[str, str]]] = {}
        for kind, steps in approval_chain.items():
            if kind not in v.APPROVAL_KINDS:
                raise Unprocessable(f"There's no approval called {kind}.")
            clean[kind] = []
            for step in steps:
                if step.get("user_id"):
                    found = await session.scalar(select(UserRecord.id).where(UserRecord.id == uuid.UUID(str(step["user_id"])), UserRecord.is_active.is_(True)))
                    if found is None:
                        raise Unprocessable("Everyone in an approval chain must be an active teammate.")
                    clean[kind].append({"user_id": str(found)})
                elif step.get("role") in ROLES:
                    clean[kind].append({"role": step["role"]})
                else:
                    raise Unprocessable("Each approval step is a teammate or a role.")
        stored["approval_chain"] = clean
    if approval_mode is not None:
        for kind, mode in approval_mode.items():
            if kind not in v.APPROVAL_KINDS:
                raise Unprocessable(f"There's no approval called {kind}.")
            if mode not in v.APPROVAL_MODES:
                raise Unprocessable("An approval is answered in order (sequence) or by all of them (all).")
        stored["approval_mode"] = dict(approval_mode)
    switched_on = bool(tasks_enabled) and not stored.get("tasks_enabled", False)
    if tasks_enabled is not None:
        stored["tasks_enabled"] = tasks_enabled
    if lead_end_statuses is not None:
        words = lead_end_statuses_of(lead_end_statuses)
        if len(words) > 12 or any(len(w) > 60 for w in words):
            raise Unprocessable("Keep the end statuses to 12 short words or phrases.")
        stored["lead_end_statuses"] = words
    if approval_email_enabled is not None:
        stored["approval_email_enabled"] = approval_email_enabled
    if approval_email_reply_capture_enabled is not None:
        stored["approval_email_reply_capture_enabled"] = approval_email_reply_capture_enabled
    if post_review_reviewers is not None:
        found_reviewers = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(post_review_reviewers), UserRecord.is_active.is_(True)))).all()) if post_review_reviewers else set()
        if len(found_reviewers) != len(set(post_review_reviewers)):
            raise Unprocessable("Everyone who reads a post-event review must be an active teammate.")
        stored["post_review_reviewers"] = [str(u) for u in dict.fromkeys(post_review_reviewers)]
    if approval_email_cc is not None:
        found = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(approval_email_cc), UserRecord.is_active.is_(True)))).all()) if approval_email_cc else set()
        if len(found) != len(set(approval_email_cc)):
            raise Unprocessable("Everyone copied on approval emails must be an active teammate.")
        stored["approval_email_cc"] = [str(u) for u in dict.fromkeys(approval_email_cc)]
    if cost_per_meeting_limit is not None:  # {"amount": null} clears it: the cost gate then shows "not set"
        stored["cost_per_meeting_limit"] = clean_cost_limit(cost_per_meeting_limit)
    if fit_thresholds_change is not None:
        stored.update(clean_fit_thresholds(fit_thresholds_change, fit_thresholds(stored)))
    row.event_sweeps = stored
    row.updated_by_id, row.updated_at = actor_id, now
    await session.commit()
    if switched_on:  # OFF -> ON: make the tasks for the items already there, once (idempotent)
        from gtm.modules.events import task_sweep

        await task_sweep.sweep(session, now)
        await session.commit()
    return await get(session)
