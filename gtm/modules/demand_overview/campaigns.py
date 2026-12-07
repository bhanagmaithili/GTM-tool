"""Campaigns and spend: each campaign (and its ad groups and ads, where the export names them) with two groups of numbers, labelled so nobody mixes them up. FROM THE AD PLATFORM: impressions, clicks, CTR, CPC, spend, the platform's own conversions,
their rate and cost. FROM THE CRM: leads, lead rate and cost per lead, MQLs and cost per MQL, SQLs, pipeline and closed won. The platform counts conversions in its own way, so the two rarely agree and are shown side by side.

The platform side is the uploaded LinkedIn and Reddit exports (campaign, ad group and ad where the file has those columns). The CRM side is placed by the lead's first-touch channel and its utm_campaign, which has to match the campaign's name or ID (case, spaces and punctuation ignored).
CRM numbers are at campaign level, because that is what the UTM carries. A paid-channel person whose utm_campaign matches no campaign is listed apart, per channel, so no lead is lost; for a channel with no uploaded export (Google Ads today) the campaigns are the utm_campaign values.
Reads only; nothing is sent. Spend is US dollars; overlapping uploads count once (spend.py)."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.demand_overview import service
from gtm.modules.demand_overview.spend import AdRow, ad_rows

ZERO = Decimal(0)
PAID_CHANNELS = ("Google Ads", "LinkedIn Ads", "Reddit Ads", "Meta Ads", "OpenAI Ads")


def norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _ratio(a: Decimal, b: Decimal, scale: int = 100, places: int = 2) -> Decimal | None:
    return (a * scale / b).quantize(Decimal(10) ** -places) if b else None


def _platform(rows: list[AdRow]) -> dict[str, Any]:
    spend = sum((r.spend for r in rows), ZERO)
    impressions, clicks, conversions = (sum((getattr(r, k) for r in rows), ZERO) for k in ("impressions", "clicks", "conversions"))
    return {
        "impressions": int(impressions.to_integral_value()), "clicks": int(clicks.to_integral_value()), "spend": spend.quantize(Decimal("0.01")), "ctr": _ratio(clicks, impressions), "cpc": _ratio(spend, clicks, 1),
        "conversions": conversions.quantize(Decimal("0.1")), "conversion_rate": _ratio(conversions, clicks), "cost_per_conversion": _ratio(spend, conversions, 1),
    }  # fmt: skip


def _crm(people: list[tuple[Any, dict]], start: datetime, end: datetime, spend: Decimal | None, clicks: Decimal | None) -> dict[str, Any]:
    leads = mqls = sqls = opps = won = 0
    pipeline = won_usd = ZERO
    for _lead, stages in people:
        for stage, (when, value) in stages.items():
            if not service._in(when, start, end):  # noqa: SLF001
                continue
            if stage == "leads":
                leads += 1
            elif stage == "mql":
                mqls += 1
            elif stage == "sql":
                sqls += 1
            elif stage == "opportunity":
                opps += 1
                pipeline += value
            elif stage == "closed_won":
                won += 1
                won_usd += value
    return {
        "leads": leads, "lead_rate": _ratio(Decimal(leads), clicks) if clicks is not None else None, "cost_per_lead": service._div(spend, leads) if spend is not None else None,  # noqa: SLF001
        "mqls": mqls, "cost_per_mql": service._div(spend, mqls) if spend is not None else None, "sqls": sqls, "opportunities": opps, "closed_won": won, "pipeline_usd": pipeline, "won_usd": won_usd,  # noqa: SLF001
    }  # fmt: skip


def _names(rows: list[AdRow], attr: str) -> list[str]:
    return sorted({getattr(r, attr) for r in rows if getattr(r, attr)})


async def build(session: AsyncSession, now: datetime, days: int) -> dict[str, Any]:
    first, last, start, end = service.period_of(days, now)
    rows, left_out, as_of = await ad_rows(session, first, last)
    _leads, _scores, _history, staged = await service.staged_people(session, now)
    by_campaign: dict[tuple[str, str], list[AdRow]] = defaultdict(list)
    for r in rows:
        by_campaign[(r.channel, norm(r.campaign_id or r.campaign))].append(r)
    names: dict[tuple[str, str], tuple[str, str]] = {}  # (channel, normalised name or id) -> the campaign it belongs to
    for key, group in by_campaign.items():
        for r in group:
            names[(r.channel, norm(r.campaign))] = key
            if r.campaign_id:
                names[(r.channel, norm(r.campaign_id))] = key
    placed: dict[tuple[str, str], list] = defaultdict(list)
    loose: dict[tuple[str, str], list] = defaultdict(list)
    for lead, stages in staged:
        a = lead.attribution or {}
        channel = a.get("touch_channel")
        if a.get("touch_group") != "Paid" or channel not in PAID_CHANNELS:
            continue
        utm = (a.get("utm_campaign") or "").strip()
        hit = names.get((channel, norm(utm))) if utm else None
        if hit:
            placed[hit].append((lead, stages))
        else:
            loose[(channel, utm or "")].append((lead, stages))
    campaigns = []
    for key, group in by_campaign.items():
        platform = _platform(group)
        people = placed.get(key, [])
        crm = _crm(people, start, end, platform["spend"], Decimal(platform["clicks"]))
        groups = []
        for g in sorted({r.ad_group or "" for r in group}):
            members = [r for r in group if (r.ad_group or "") == g]
            groups.append({"name": g or None, "platform": _platform(members), "ads": [{"name": a, "platform": _platform([r for r in members if r.ad == a])} for a in _names(members, "ad")]})
        campaigns.append({"channel": key[0], "campaign": group[0].campaign, "campaign_id": group[0].campaign_id, "platform": platform, "crm": crm, "matched": bool(people), "ad_groups": groups if any(g["name"] or g["ads"] for g in groups) else []})
    campaigns.sort(key=lambda c: -c["platform"]["spend"])
    unmatched = []
    for (channel, utm), people in sorted(loose.items(), key=lambda kv: -len(kv[1])):
        crm = _crm(people, start, end, None, None)
        if crm["leads"] or crm["mqls"] or crm["sqls"]:
            unmatched.append({"channel": channel, "utm_campaign": utm or None, "has_export": any(r.channel == channel for r in rows), **{k: crm[k] for k in ("leads", "mqls", "sqls", "opportunities", "closed_won", "pipeline_usd")}})
    return {
        "period": {"start": first, "end": last, "days": days}, "campaigns": campaigns, "unmatched": unmatched, "left_out_currencies": left_out, "as_of": as_of,
        "totals": {"platform": _platform(rows), "matched_leads": sum(c["crm"]["leads"] for c in campaigns), "unmatched_leads": sum(u["leads"] for u in unmatched)},
    }  # fmt: skip
