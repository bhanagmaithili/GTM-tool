"""Which channel a lead came in through, by the Demand gen flow document's rules ("Channels, and how a lead is placed in one").

The first rule that matches wins, from the top: a click ID, then the UTM tags, then the referring site. The OpenAI Ads click ID, G2, events, email replies and the PR domain list have no data to go by yet, so they are not placed here.
Only a website form can say "Direct": a lead with nothing to go on that did not come from a form (an import, a lead added by hand) is left unplaced instead of being called Direct.
Placement reads the lead's own attribution and never fails a lead: it returns a channel and its group, or nothing.
"""
from __future__ import annotations

from urllib.parse import urlsplit

KEYS = ("touch_channel", "touch_group")  # written into the lead's attribution beside the UTMs
OWN_SITE = ("beacon.li",)  # a visit that came from our own pages is not a referral

_CLICK_ID = (("gclid", "Google Ads"), ("gbraid", "Google Ads"), ("wbraid", "Google Ads"), ("li_fat_id", "LinkedIn Ads"), ("rdt_cid", "Reddit Ads"), ("fbclid", "Meta Ads"), ("fbc", "Meta Ads"))
_PAID_UTM = {("google", "cpc"): "Google Ads", ("linkedin", "paid"): "LinkedIn Ads", ("reddit", "paid"): "Reddit Ads", ("meta", "paid"): "Meta Ads", ("chatgpt", "paid"): "OpenAI Ads"}
_SOCIAL = {"linkedin": "LinkedIn", "reddit": "Reddit", "x": "X", "twitter": "X", "quora": "Quora", "medium": "Medium"}
_SOCIAL_HOSTS = {"linkedin.com": "LinkedIn", "lnkd.in": "LinkedIn", "reddit.com": "Reddit", "x.com": "X", "twitter.com": "X", "t.co": "X", "quora.com": "Quora", "medium.com": "Medium"}
_AI_HOSTS = {"chatgpt.com": "ChatGPT", "chat.openai.com": "ChatGPT", "perplexity.ai": "Perplexity", "gemini.google.com": "Gemini", "copilot.microsoft.com": "Copilot", "claude.ai": "Claude"}
_SEARCH_HOSTS = {"google.com": "Google", "bing.com": "Bing"}


def _host(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = (urlsplit(url if "//" in url else f"//{url}").hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _on(host: str, table: dict[str, str]) -> str | None:
    """The entry whose domain is the host or a parent of it (gemini.google.com is Gemini, not Google search)."""
    return next((name for domain, name in sorted(table.items(), key=lambda pair: -len(pair[0])) if host == domain or host.endswith(f".{domain}")), None)


def place(attribution: dict[str, str], *, website: bool = False) -> dict[str, str]:
    """{"touch_channel", "touch_group"} for this touch, or {} when nothing says where it came from and it is not a website form."""
    a = attribution or {}
    for key, name in _CLICK_ID:
        if a.get(key):
            return _put(name, "Paid")
    source, medium = (a.get("utm_source") or "").lower(), (a.get("utm_medium") or "").lower()
    if name := _PAID_UTM.get((source, medium)):
        return _put(name, "Paid")
    if medium == "social" and (network := _SOCIAL.get(source)):
        return _put(network, "Organic social")
    if medium == "pr":
        return _put("Press coverage", "PR")
    if medium == "referral":
        return _put("Referral", "Referral")
    host = _host(a.get("referrer_url"))
    if host and not any(host == own or host.endswith(f".{own}") for own in OWN_SITE):
        if ai := _on(host, _AI_HOSTS):
            return _put(ai, "AI answers")
        if search := _on(host, _SEARCH_HOSTS):
            return _put(search, "Organic search")
        if network := _on(host, _SOCIAL_HOSTS):
            return _put(network, "Organic social")
        return _put(host, "Referral")
    if source or medium or a.get("utm_campaign"):
        return _put("Other tagged link", "Other")  # tagged, but not by a rule above: shown as it is, never called Direct
    return _put("Direct", "Direct") if website else {}


def _put(channel: str, group: str) -> dict[str, str]:
    return {"touch_channel": channel, "touch_group": group}
