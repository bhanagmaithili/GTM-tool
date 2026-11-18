"""website_sanity (Website sanity check): the same Marketing Site Audit agent as ``site``, so the same input: at most 5 live pages, naming rules, approved facts, known URLs and the link-check limit.

See ``audits_in_site``. The flat list of every live page this audit used to send is gone (the agent reads 5 pages a run; Studio adds the sitemap itself). Read-only.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_in_site


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    return await audits_in_site.inputs(session, subject, event, need_pages=False)  # no CRM page is not nothing to check: Studio adds the sitemap
