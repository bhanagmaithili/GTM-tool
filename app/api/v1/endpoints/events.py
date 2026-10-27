"""Event tags on prospects and accounts — the shared event list (filter
dropdown options) and the bulk add/remove used by the Prospecting and Account
Sourcing "Add to event" actions and the detail-page chips."""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.dependencies import CurrentUser, DBSession
from app.core.exceptions import ValidationError
from app.models.company import Company
from app.models.contact import Contact
from app.repositories.company import CompanyRepository
from app.repositories.contact import ContactRepository
from app.services.contact_access import authorize_contact_edit
from app.services.record_access import authorize_company_edit, can_edit_record
from app.services.event_options import DEFAULT_EVENT_OPTIONS, clean_options, rename_event_everywhere
from app.services.event_tags import canonicalize, clean_event, known_events, merge_events
from app.services.marketing_origin import (
    DEFAULT_CHANNELS,
    FIXED_CHANNEL_KEYS,
    MAX_CHANNEL_LABEL_LEN,
    current_channel_options,
    make_channel_key,
)
from app.services.permissions import get_workspace_settings_row

router = APIRouter(prefix="/events", tags=["events"])

MAX_EVENT_LEN = 200


class EventTagPayload(BaseModel):
    event: str
    contact_ids: list[UUID] = Field(default_factory=list)
    company_ids: list[UUID] = Field(default_factory=list)
    action: Literal["add", "remove"] = "add"
    # Add only: also tag the selected prospects' accounts, so the Account
    # Sourcing filter agrees with the Prospecting one.
    include_companies: bool = True


class EventTagResult(BaseModel):
    event: str
    contacts_changed: int
    companies_changed: int


@router.get("", response_model=list[str])
async def list_events(session: DBSession, _user: CurrentUser):
    """Every event name currently tagged on any prospect or account."""
    names = await known_events(session)
    return sorted(names.values(), key=str.lower)


@router.post("/tag", response_model=EventTagResult)
async def tag_event(payload: EventTagPayload, session: DBSession, current_user: CurrentUser):
    event = clean_event(payload.event)
    if not event:
        raise ValidationError("Event name is required")
    if len(event) > MAX_EVENT_LEN:
        raise ValidationError(f"Event name must be {MAX_EVENT_LEN} characters or fewer")
    if not payload.contact_ids and not payload.company_ids:
        raise ValidationError("Select at least one prospect or account")

    known = await known_events(session)
    event = canonicalize([event], known)[0]
    adding = payload.action == "add"

    contacts: list[Contact] = []
    if payload.contact_ids:
        contacts = list(
            (
                await session.execute(
                    (await ContactRepository.visible_to(session, current_user)).where(
                        Contact.id.in_(payload.contact_ids)
                    )
                )
            ).scalars().all()
        )

    for contact in contacts:
        await authorize_contact_edit(session, current_user, contact)

    company_ids = set(payload.company_ids)
    if adding and payload.include_companies:
        company_ids.update(c.company_id for c in contacts if c.company_id)
    companies: list[Company] = []
    if company_ids:
        companies = list(
            (
                await session.execute(
                    CompanyRepository.visible_to(current_user, include_disabled=True).where(
                        Company.id.in_(company_ids)
                    )
                )
            ).scalars().all()
        )

    for company in companies:
        if company.id in payload.company_ids:
            authorize_company_edit(current_user, company)
    companies = [company for company in companies if can_edit_record(current_user, company)]

    def _apply(record) -> bool:
        current = list(record.events or [])
        if adding:
            updated = merge_events(current, [event])
        else:
            updated = [e for e in current if e.lower() != event.lower()]
        if updated == current:
            return False
        record.events = updated
        session.add(record)
        return True

    contacts_changed = sum(1 for c in contacts if _apply(c))
    companies_changed = sum(1 for c in companies if _apply(c))
    await session.commit()
    return EventTagResult(event=event, contacts_changed=contacts_changed, companies_changed=companies_changed)


# ── Shared editable event list ────────────────────────────────────────────────
# One list feeds the deal "Marketing lead → Events" dropdown, the deal drawer
# and the Marketing Inbound forms. Anyone signed in can edit it; renames carry
# through to the records that use the old name, removals only hide the name.


class EventOptionsRead(BaseModel):
    options: list[str]


class EventRename(BaseModel):
    from_name: str
    to_name: str


class EventOptionsUpdate(BaseModel):
    options: list[str]
    renames: list[EventRename] = Field(default_factory=list)


class EventOptionsSaved(BaseModel):
    options: list[str]
    renamed_records: int


@router.get("/options", response_model=EventOptionsRead)
async def get_event_options(session: DBSession, _user: CurrentUser):
    row = await get_workspace_settings_row(session)
    options = clean_options(row.event_options) if row.event_options is not None else list(DEFAULT_EVENT_OPTIONS)
    return EventOptionsRead(options=options)


@router.put("/options", response_model=EventOptionsSaved)
async def save_event_options(payload: EventOptionsUpdate, session: DBSession, _user: CurrentUser):
    options = clean_options(payload.options)
    if not options:
        raise ValidationError("Keep at least one event in the list.")
    renamed_records = 0
    for rename in payload.renames:
        old = " ".join((rename.from_name or "").split())
        new = " ".join((rename.to_name or "").split())
        if not old or not new or old == new or new not in options:
            continue
        counts = await rename_event_everywhere(session, old, new)
        renamed_records += sum(counts.values())
    row = await get_workspace_settings_row(session)
    row.event_options = options
    session.add(row)
    await session.commit()
    return EventOptionsSaved(options=options, renamed_records=renamed_records)


# ── Shared editable channel list ──────────────────────────────────────────────
# Feeds the deal "Marketing lead" dropdown and the Marketing Inbound forms.
# Anyone signed in can edit it. A channel's key never changes — only its label —
# so renaming needs no record updates; removing only hides it from dropdowns.
# "Events" and "Other" are fixed (they drive the event dropdown / free text).


class ChannelOption(BaseModel):
    value: str
    label: str
    # The channel's own editable options (shown as the second dropdown).
    items: list[str] = Field(default_factory=list)


class ChannelOptionsRead(BaseModel):
    options: list[ChannelOption]


class ChannelOptionIn(BaseModel):
    value: str | None = None  # existing channel key; omit for a new channel
    label: str


class ChannelOptionsUpdate(BaseModel):
    options: list[ChannelOptionIn]


def _visible(options: list[dict]) -> list[ChannelOption]:
    return [
        ChannelOption(value=o["value"], label=o.get("label") or o["value"], items=list(o.get("items") or []))
        for o in options
        if not o.get("hidden")
    ]


@router.get("/channels", response_model=ChannelOptionsRead)
async def get_channel_options(session: DBSession, _user: CurrentUser):
    return ChannelOptionsRead(options=_visible(await current_channel_options(session)))


@router.put("/channels", response_model=ChannelOptionsRead)
async def save_channel_options(payload: ChannelOptionsUpdate, session: DBSession, _user: CurrentUser):
    stored = await current_channel_options(session)
    by_key = {o["value"]: o for o in stored}
    taken = set(by_key)
    result: list[dict] = []
    seen_labels: set[str] = set()
    for item in payload.options:
        label = " ".join((item.label or "").split())[:MAX_CHANNEL_LABEL_LEN]
        if item.value in FIXED_CHANNEL_KEYS:
            # Fixed channels keep their label; they're re-added below if missing.
            continue
        if not label:
            continue
        if label.lower() in seen_labels:
            raise ValidationError(f'"{label}" is in the list twice.')
        seen_labels.add(label.lower())
        if item.value and item.value in by_key:
            result.append({"value": item.value, "label": label, "items": list(by_key[item.value].get("items") or [])})
        else:
            key = make_channel_key(label, taken)
            taken.add(key)
            result.append({"value": key, "label": label, "items": []})
    for key in FIXED_CHANNEL_KEYS:
        fixed = next(c for c in DEFAULT_CHANNELS if c["value"] == key)
        result.append(dict(fixed))
    kept = {o["value"] for o in result}
    # Removed channels are hidden, not forgotten, so records keep their label.
    for old in stored:
        if old["value"] not in kept:
            result.append({
                "value": old["value"],
                "label": old.get("label") or old["value"],
                "items": list(old.get("items") or []),
                "hidden": True,
            })
    row = await get_workspace_settings_row(session)
    row.channel_options = result
    session.add(row)
    await session.commit()
    return ChannelOptionsRead(options=_visible(result))


class ChannelItemsUpdate(BaseModel):
    items: list[str]
    renames: list[EventRename] = Field(default_factory=list)


@router.put("/channels/{key}/items", response_model=ChannelOptionsRead)
async def save_channel_items(key: str, payload: ChannelItemsUpdate, session: DBSession, _user: CurrentUser):
    """Edit one channel's own option list (the second dropdown). Renames carry
    through to leads and deals that use the old option; removing only hides it."""
    from fastapi import HTTPException
    from sqlalchemy import text as sql_text

    if key in FIXED_CHANNEL_KEYS:
        raise HTTPException(status_code=400, detail="Events and Other don't have an option list.")
    stored = await current_channel_options(session)
    entry = next((o for o in stored if o["value"] == key), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    items = clean_options(payload.items)
    for rename in payload.renames:
        old = " ".join((rename.from_name or "").split())
        new = " ".join((rename.to_name or "").split())
        if not old or not new or old == new or new not in items:
            continue
        params = {"old_v": f"{key}:{old}", "new_v": f"{key}:{new}"}
        await session.execute(sql_text("UPDATE deals SET marketing_source = :new_v WHERE marketing_source = :old_v"), params)
        for table in ("companies", "contacts"):
            await session.execute(sql_text(f"UPDATE {table} SET marketing_channel = :new_v WHERE marketing_channel = :old_v"), params)
    entry["items"] = items
    row = await get_workspace_settings_row(session)
    row.channel_options = stored
    session.add(row)
    await session.commit()
    return ChannelOptionsRead(options=_visible(stored))
