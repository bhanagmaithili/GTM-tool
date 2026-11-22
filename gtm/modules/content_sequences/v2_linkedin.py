"""The Studio v2 LinkedIn Packager (company page and Founder and leader posts): its input built from what the CRM knows, and its answer read back and checked by the CRM before a package is kept. Pure: no database, no network, nothing sent or spent.
``build(src)`` returns the contract's input (format social, piece, profile{id,name,type}, approver, approved_at, utm_rules{motion}, optional cta and attachments) or raises ``Refused`` naming what a person must set, BEFORE the call (a packager that is going to be blocked costs money).
``read(parsed, sent)`` returns the package, or why there is none; it re-checks what the contract promises (target, the profile, the tracked link, 3 000 characters, no leftover marker, no number that is not in the approved text), so a wrong package is never stored.
The drafter and checker of this channel are ESK's (social-drafter, checker-short-formats): not here. Registry line for CP1: ``register("linkedin-packager", build, read, SPECS["linkedin-packager"])``."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from gtm.modules.content_sequences import v2_inputs, v2_results
from gtm.modules.content_sequences.v2_inputs import Refused, Source

NAME = "linkedin-packager"
LIMIT = 40_000  # Studio's input limit for this workflow (Marketing agent, 22 Nov, after the double-count fix); the CRM's flat budget no longer applies
MAX_CHARS = 3000  # LinkedIn's post limit, and the contract's
COMPANY_WORDS = ("company page",)  # a channel named "LinkedIn company page"
MARKERS = re.compile(r"\[\s*(to confirm|number to confirm|s\s*:[^\]]*)\s*\]|\bTODO\b", re.I)  # the contract's blocking markers: [to confirm], [number to confirm], [S:...], TODO
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
UNKNOWN_MOTIONS = ("", "unknown", "none")
NOT_APPROVED = "Not sent to Studio: this piece is not approved yet (no approver or approval time), so there is nothing to package. Nothing was spent."


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def profile_of(src: Source) -> dict[str, str]:
    """Who the post goes up as. The company page is the company ({id beacon-company-page, name Beacon, type company}: fixed, the CRM knows it); a founder or leader is the piece's byline person ({id: their name as a slug, name, type person}).
    A person's post with no byline person is refused: the CRM cannot know whose profile it is (needs a person: set the byline on the piece)."""
    byline = src.old.get("byline") if isinstance(src.old.get("byline"), dict) else {}
    if _text(byline.get("kind")) == "company" or any(w in src.channel.lower() for w in COMPANY_WORDS):
        return {**v2_inputs.COMPANY_PROFILE, "name": _text(byline.get("name")) or v2_inputs.COMPANY_PROFILE["name"]}
    name = _text(byline.get("name"))
    if not name or not slug(name):
        raise Refused("Not sent to Studio: this post has no person to post it as. Set the byline (the founder or leader) on the piece first. Nothing was spent.")
    return {"id": slug(name), "name": name, "type": "person"}


def motion_of(old: dict[str, Any]) -> str | None:
    """The motion the tracked link's campaign starts with: the sales motion when the CRM knows it, else the sequence's own word; never the placeholder 'unknown'."""
    for key in ("sales_motion", "motion"):
        value = _text(old.get(key))
        if value.lower() not in UNKNOWN_MOTIONS:
            return value
    return None


def build(src: Source) -> dict[str, Any]:
    """The linkedin-packager input, or ``Refused`` (plain reason, before any call)."""
    spec = v2_inputs.SPECS[NAME]
    old = src.old
    piece = old.get("piece") if isinstance(old.get("piece"), dict) else {}
    title, body = _text(piece.get("title")), _text(piece.get("body") or piece.get("body_md"))
    approver = old.get("approver") if isinstance(old.get("approver"), dict) else {}
    if not approver.get("id") or not _text(old.get("approved_at")):
        raise Refused(NOT_APPROVED)
    if not body:
        raise Refused("Not sent to Studio: the approved piece has no text. Nothing was spent.")
    if MARKERS.search(body):
        raise Refused("Not sent to Studio: the text still has a marker ([to confirm], [number to confirm], [S:...] or TODO). Resolve it first; the packager would block it. Nothing was spent.")
    if len(body) > MAX_CHARS:
        raise Refused(f"Not sent to Studio: the text is {len(body):,} characters and LinkedIn allows {MAX_CHARS:,}. Shorten it first. Nothing was spent.")
    profile = profile_of(src)
    motion = motion_of(old)
    if motion is None:
        raise Refused("Not sent to Studio: set the motion on the sequence first (it starts the tracked link's campaign name). Nothing was spent.")
    cta = old.get("cta") if isinstance(old.get("cta"), dict) else {}
    url = _text(cta.get("destination_url"))
    if not url and v2_inputs.PLACEHOLDER_TEXT.search(body):
        raise Refused("Not sent to Studio: " + v2_inputs.PLACEHOLDER_WORDS + " Nothing was spent.")
    out: dict[str, Any] = {"channel": src.channel, "channel_type": src.channel_type, "step": src.step, "format": spec.fmt, "piece": {"title": title or " ".join(body.split()[:10])[:300], "body_md": body},
                           "profile": profile, "approver": {"id": str(approver["id"]), "name": _text(approver.get("name")) or None}, "approved_at": _text(old.get("approved_at")), "utm_rules": {"motion": motion}, "attachments": []}
    if url:
        out["cta"] = {"destination_url": url}
    out = {k: v for k, v in out.items() if k in spec.keys}
    if (n := v2_inputs.size_of(out)) > LIMIT:
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, limit {LIMIT:,}). Nothing was spent.")
    if gone := v2_inputs.missing(spec, out):
        raise Refused("Not sent to Studio: missing " + "; ".join(gone) + ". Nothing was spent; it is sent once this is set.")
    return out


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(text)}


def problems(package: dict[str, Any], sent: dict[str, Any] | None) -> list[str]:
    """What is wrong with a package the packager called succeeded, by the contract's own promises. Empty when it can be kept. ``sent`` (what build returned) turns on the checks that compare with the input."""
    sent = sent or {}
    bad: list[str] = []
    copy = package.get("copy_text")
    if package.get("target") != "linkedin":
        bad.append(f"the package is for '{package.get('target')}', not LinkedIn")
    if not isinstance(copy, str) or not copy.strip():
        bad.append("the post text is empty")
        copy = ""
    if len(copy) > MAX_CHARS:
        bad.append(f"the post is {len(copy):,} characters (limit {MAX_CHARS:,})")
    if MARKERS.search(copy):
        bad.append("the post still has a marker")
    if (profile := sent.get("profile")) and (package.get("profile") or {}).get("id") != profile.get("id"):
        bad.append("the package is for a different profile than the one asked for")
    link = package.get("link") if isinstance(package.get("link"), dict) else {}
    query = parse_qs(urlparse(str(link.get("url") or "")).query)
    if link and (query.get("utm_source") != ["linkedin"] or query.get("utm_medium") != ["social"] or not query.get("utm_campaign") or (profile and query.get("utm_content") != [profile["id"]])):
        bad.append("the tracked link is not the LinkedIn one (source, medium, campaign and content)")
    if sent.get("cta") and not link.get("url"):
        bad.append("the call-to-action link is missing")
    approved = (sent.get("piece") or {}).get("body_md")
    if isinstance(approved, str) and _numbers(copy) - _numbers(approved):
        bad.append("the post has a number that is not in the approved text")
    if sent and ((package.get("approved_by") or {}).get("id") != (sent.get("approver") or {}).get("id") or package.get("approved_at") != sent.get("approved_at")):
        bad.append("the approver or approval time differs from the approval")
    return bad


def read(parsed: dict[str, Any], sent: dict[str, Any] | None = None) -> v2_results.PackageOut:
    """``parsed`` is the answer as unwrapped ({status, errors, result}). The package as sent when it passes ``problems``; else ``blocked`` with the plain reason (the run is then partial, never a stored package)."""
    parsed = parsed if isinstance(parsed, dict) else {}
    out = v2_results.package_from(parsed.get("result"), parsed.get("status"), [e for e in parsed.get("errors") or [] if isinstance(e, str)])
    if out.package is None:
        return out
    if bad := problems(out.package, sent):
        return v2_results.PackageOut(None, "The LinkedIn package failed the CRM's own check: " + "; ".join(bad) + ".")
    return out
