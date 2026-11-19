"""Zippy adds FAQ suggestions for an admin to review. It never approves one: the cleaning and the writing are in ``gtm.modules.faq.zippy``."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from gtm.modules.assistant.toolkit import Tool, ToolContext, Verbatim
from gtm.modules.faq import notify, zippy
from gtm.platform import workspace
from gtm.platform.errors import BadRequest
from gtm.platform.types import utc_now_naive


class FaqItem(BaseModel):
    question: str = Field(max_length=400, description="One general question as a sentence ending in ?")
    answer: str | None = Field(None, max_length=1500, description="A short generic answer. Leave empty if the source gives none.")
    topic: str | None = Field(None, max_length=60, description="A short topic such as security, integrations or pricing.")
    names_to_remove: list[str] = Field(default_factory=list, max_length=40, description="Every person and company name in the source, so they are taken out.")


class FaqParams(BaseModel):
    items: list[FaqItem] = Field(min_length=1, max_length=zippy.MAX_BATCH)
    confirmed: bool = Field(False, description="True only after the person said yes to a preview.")


async def add_faq_suggestions(ctx: ToolContext, p: FaqParams) -> Any:
    if ctx.actor is None:
        raise BadRequest("Nobody is signed in.")
    now = utc_now_naive()
    result = await zippy.add(ctx.session, ctx.actor.user_id, [item.model_dump() for item in p.items], now, confirmed=p.confirmed)
    if result["added"]:
        await notify.tell(ctx.session, now, workspace=workspace.current(ctx.session), skip=ctx.actor.user_id)  # the person who asked already knows
    return Verbatim(zippy.report(result))


TOOLS = [
    Tool("add_faq_suggestions", "Add questions and answers to the FAQ SUGGESTIONS an admin reviews on Settings → FAQs, when the person asks you to add something to FAQs "
         "(pasted text, a forwarded email, a conversation, a sheet). Write each item yourself first: one general question and a short generic answer, with no company "
         "names, people, links, emails, phone numbers or figures, and list every name you removed in names_to_remove. No answer in the source: leave it empty and it is "
         "added as NEEDS ANSWER. It only adds suggestions and cannot approve one. With more than 10 items it only previews: show the person the list and, once they say yes, "
         "call again with the same items and confirmed=true.", FaqParams, add_faq_suggestions, "Adding FAQ suggestions",
         lambda p: f"Added {len(p.items)} FAQ suggestion{'s' if len(p.items) != 1 else ''}" if p.confirmed or len(p.items) <= zippy.PREVIEW_OVER else "Previewed FAQ suggestions", writes=True),
]
