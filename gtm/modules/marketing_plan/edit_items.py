"""Action items from the Control panel: add one under a motion, or reassign and re-date one. Items are Marketing tasks, so owners find them in their own My day and Tasks."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import campaigns, edit, roles, items as items_mod, trail
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.platform.types import utc_now_naive
from gtm.platform.errors import NotFound, Unprocessable


async def _channel_ok(session: AsyncSession, motion: MotionRecord, channel: str | None) -> None:
    from sqlalchemy import select

    from gtm.modules.marketing_plan.models import ChannelRecord

    if channel and await session.scalar(select(ChannelRecord.id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == channel)) is None:
        raise Unprocessable("That channel isn't one of this motion's.")


async def add_item(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, body: Any) -> uuid.UUID:
    if not await items_mod.writable(session):
        raise Unprocessable("Marketing tasks do not carry a program yet, so the plan cannot file action items.")
    title = body.title.strip()
    if not title:
        raise Unprocessable("An action item needs a title.")
    await edit.require_users(session, body.owner_id, body.approver_id)
    await _channel_ok(session, motion, body.channel)
    owner_role, approver_role = roles.check(body.owner_role), roles.check(body.approver_role)
    await _account_ok(session, body.account_id)
    if body.owner_id is None and owner_role:
        body.owner_id = await roles.resolve(session, owner_role, account_id=body.account_id)
    if body.approver_id is None and approver_role:
        body.approver_id = await roles.resolve(session, approver_role, account_id=body.account_id)
    nobody = bool(owner_role) and body.owner_id is None
    task_id = await items_mod.create(
        session, program=motion.program_value or motion.key, by=actor_id, title=title, channel=body.channel, owner_id=body.owner_id, approver_id=body.approver_id,
        due_at=body.due_at, done_when=(body.done_when or "").strip() or None, recurrence=body.recurrence, item_type=body.item_type, unassigned=nobody,
        extra={"source": body.source if body.source != "person" else None, "source_ref": (body.source_ref or "").strip() or None, "plan_status": body.status if body.status != "todo" else None,
               "owner_role": owner_role, "approver_role": approver_role, "account_id": str(body.account_id) if body.account_id and (owner_role or approver_role) else None,
               "campaign_ref": await campaigns.check(session, body.campaign_ref) if body.item_type == "campaign" else None})
    if body.item_type == "content":
        await _file_for_review(session, motion, task_id, actor_id, body, title)
    trail.created(session, by=actor_id, motion_id=motion.id, kind="item", record_id=task_id, name=title)
    who = await edit.name_of(session, body.owner_id or (None if nobody else actor_id)) or f"{roles.label(owner_role)} (not yet a person)"
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Added the action item \"{title}\" under {motion.name}, owned by {who}.")
    return task_id


async def _account_ok(session: AsyncSession, account_id: uuid.UUID | None) -> None:
    if account_id is None:
        return
    from sqlalchemy import column, select as pick, table
    from sqlalchemy.dialects.postgresql import UUID

    if await session.scalar(pick(column("id", UUID)).select_from(table("companies")).where(column("id", UUID) == account_id)) is None:
        raise Unprocessable("That account isn't in the CRM.")


async def _file_for_review(session: AsyncSession, motion: MotionRecord, task_id: uuid.UUID, actor_id: uuid.UUID, body: Any, title: str) -> None:
    """A Content item also opens its piece in Review and send (a draft with the same owner and approver), so the writer finds it in both places."""
    from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord

    piece = ContentPieceRecord(kind="post", title=title[:300], channel=body.channel, program=motion.program_value or motion.key, author_id=body.owner_id or actor_id,
                               owner_id=body.owner_id or actor_id, approver_id=body.approver_id, created_by_id=actor_id)
    session.add(piece)
    await session.flush()
    session.add(ContentPieceEventRecord(piece_id=piece.id, kind="created", by_id=actor_id, body="Opened from the Control panel action item."))
    await items_mod.merge_payload(session, task_id, {"piece_id": str(piece.id)})


async def mark_posted(session: AsyncSession, motion: MotionRecord, task_id: uuid.UUID, actor_id: uuid.UUID, url: str) -> None:
    """Posted: the item closes, the link is written on it and, for a Content item, on its piece. A person posts; nothing is sent from here."""
    from urllib.parse import urlparse

    from sqlalchemy import select

    from gtm.modules.content.models import ContentPieceRecord

    now = await items_mod.current(session, task_id)
    if now is None or now["program"] != (motion.program_value or motion.key):
        raise NotFound("That action item isn't in this motion.")
    link = url.strip()
    parsed = urlparse(link)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Unprocessable("Give the address where it was posted (starting with http:// or https://).")
    payload = await items_mod.payload_of(session, task_id)
    piece = await session.scalar(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(payload["piece_id"]))) if payload.get("piece_id") else None
    if piece is not None and piece.status not in ("approved", "posted"):
        raise Unprocessable("This item's draft isn't approved yet. Approve it in Review and send first, then mark it as posted.")
    await items_mod.complete(session, task_id)
    await items_mod.merge_payload(session, task_id, {"published_link": link, "plan_status": None})
    if piece is not None:
        if not piece.posted_url:
            piece.posted_url, piece.posted_at = link, utc_now_naive()
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="item", record_id=task_id, action="posted", diffs={"published_link": (None, link), "status": ("open", "done")})
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Marked \"{now['title']}\" as posted: {link}")


async def change_item(session: AsyncSession, motion: MotionRecord, task_id: uuid.UUID, actor_id: uuid.UUID, sent: dict[str, Any]) -> None:
    now = await items_mod.current(session, task_id)
    if now is None or now["program"] != (motion.program_value or motion.key):
        raise NotFound("That action item isn't in this motion.")
    if "title" in sent and not (sent["title"] or "").strip():
        raise Unprocessable("An action item needs a title.")
    held = await items_mod.payload_of(session, task_id)
    role_keys = {k: sent.pop(k) for k in ("owner_role", "approver_role", "account_id") if k in sent}
    owner_role = roles.check(role_keys["owner_role"]) if "owner_role" in role_keys else held.get("owner_role")
    if "owner_id" in sent and sent["owner_id"] is None and not owner_role:
        raise Unprocessable("An action item needs an owner (or a role to resolve to one).")
    await _account_ok(session, role_keys.get("account_id"))
    sent = {k: (v.strip() or None if isinstance(v, str) else v) for k, v in sent.items()}
    await edit.require_users(session, sent.get("owner_id"), sent.get("approver_id"))
    await _channel_ok(session, motion, sent.get("channel"))
    status = sent.pop("status", None) if "status" in sent else None
    link = sent.pop("campaign_ref", False) if "campaign_ref" in sent else False
    account = role_keys.get("account_id") if "account_id" in role_keys else (uuid.UUID(held["account_id"]) if held.get("account_id") else None)
    if role_keys.get("owner_role") and "owner_id" not in sent and now["owner_id"] is None:
        sent["owner_id"] = await roles.resolve(session, owner_role, account_id=account)
    approver_role = roles.check(role_keys["approver_role"]) if "approver_role" in role_keys else held.get("approver_role")
    if role_keys.get("approver_role") and "approver_id" not in sent and now["approver_id"] is None:
        sent["approver_id"] = await roles.resolve(session, approver_role, account_id=account)
    diffs = {k: (now[k], v) for k, v in sent.items()}
    owner_changed = "owner_id" in sent and sent["owner_id"] != now["owner_id"]
    due_changed = "due_at" in sent and (sent["due_at"].replace(tzinfo=None) if sent["due_at"] else None) != now["due_at"]
    if "owner_id" in diffs:
        diffs["owner_id"] = (await edit.name_of(session, now["owner_id"]), await edit.name_of(session, sent["owner_id"]))
    if sent:
        await items_mod.change(session, task_id, sent)
    if role_keys:
        await items_mod.merge_payload(session, task_id, {k: (str(v) if k == "account_id" and v else v) for k, v in role_keys.items()})
        for k, v in role_keys.items():
            diffs[k] = (held.get(k), v)
    if link is not False:
        before = (await items_mod.payload_of(session, task_id)).get("campaign_ref")
        after = await campaigns.check(session, link)
        await items_mod.merge_payload(session, task_id, {"campaign_ref": after})
        diffs["campaign_ref"] = (before, after)
    if status is not None:
        before = (await items_mod.payload_of(session, task_id)).get("plan_status") or "todo"
        await items_mod.merge_payload(session, task_id, {"plan_status": status if status != "todo" else None})
        diffs["status"] = (before, status)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="item", record_id=task_id, action="reassign" if owner_changed else "redate" if due_changed else "edit", diffs=diffs)
    if owner_changed:
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Reassigned \"{now['title']}\" to {diffs['owner_id'][1]}.")
