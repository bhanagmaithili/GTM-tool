"""The Site audit agent's request and reply, as the Marketing agent's contract says (23 Nov, "Phase 2 Studio contracts", point 2). Pure functions: nothing is sent, written or spent here.

REQUEST: one JSON object, ``{slot "marketing.audit.site", run_id, crm_run_id, data}`` with run_id and crm_run_id the SAME value (run_id switches the agent to the CRM reply shape) and ``data = {pages, site_default_meta, naming_rules, approved_facts, known_urls, max_link_checks}``.
The agent audits at most 5 pages per call, so a run's pages are split into calls of 5 sent one after another (``parts``); a run never carries more than ``audits_in_site.RUN_PAGES``.
REPLY: either the CRM shape ``{crm_run_id, findings[{title, detail, channel, severity, fingerprint, asset_ref, url}], summary, complete, checked[]}`` or the agent's native one
``{slot, crm_run_id, status ok|partial|error, render_note, pages[], findings[{finding_key, motion, channel, severity, title, evidence, suggested_owner, suggested_fix, needs_approval}], truncated}`` (yes/no as the strings 'true' / 'false'); ``normalise`` turns the native one into the CRM shape.
"""
from __future__ import annotations

from typing import Any

from gtm.modules.marketing_plan import audits_in_site, audits_words

SLOT = "marketing.audit.site"  # the agent's slot, whichever of the site audits (site, website sanity) is running it
KEYS = tuple(audits_words.LABELS)  # pages, site_default_meta, naming_rules, approved_facts, known_urls, max_link_checks
MAX_FINDINGS = 30  # the agent's own limit per reply


def parts(pages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The run's pages as calls of at most 5, at most ``RUN_PAGES`` in all; at least one call (an empty page list is still sent: Studio adds the sitemap itself for the website sanity check)."""
    return audits_in_site.chunks(pages[:audits_in_site.RUN_PAGES]) or [[]]


def data_of(inputs: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """The contract's six keys for ONE call, in that order, nothing else (the CRM's own callback instruction and any other key stay at home)."""
    return {k: (pages if k == "pages" else inputs.get(k)) for k in KEYS}


def request(run_id: Any, inputs: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    return {"slot": SLOT, "run_id": str(run_id), "crm_run_id": str(run_id), "data": data_of(inputs, pages)}


def _flag(value: Any) -> bool:
    return value is True or str(value).strip().lower() == "true"


def _is_native(out: dict[str, Any]) -> bool:
    items = out.get("findings")
    return "slot" in out or "render_note" in out or (isinstance(items, list) and any(isinstance(f, dict) and "finding_key" in f for f in items))


def normalise(out: dict[str, Any]) -> dict[str, Any]:
    """The agent's answer in the CRM shape. A CRM-shape answer is returned as it is except that ``complete`` given as the text 'true' / 'false' becomes a real boolean; a native one is mapped:
    finding_key -> fingerprint, evidence + suggested_fix -> detail, status 'ok' (and truncated not 'true') -> complete, the fetched pages -> checked, render_note kept as the summary when there is none."""
    if not isinstance(out, dict):
        return out
    if not _is_native(out):
        if isinstance(out.get("complete"), str):
            return {**out, "complete": _flag(out["complete"])}
        return out
    pages = [p for p in out.get("pages") or [] if isinstance(p, dict)]
    rows = []
    for f in (out.get("findings") or [])[:MAX_FINDINGS]:
        if not isinstance(f, dict) or not str(f.get("title") or "").strip():
            continue  # a finding without a title is dropped (the CRM shape's own rule)
        detail = "\n\n".join(str(x).strip() for x in (f.get("evidence"), f.get("suggested_fix") and f"Suggested fix: {str(f['suggested_fix']).strip()}") if x and str(x).strip())
        page = str(f.get("url") or f.get("asset_ref") or "").strip() or None
        rows.append({"title": f["title"], "detail": detail or None, "channel": f.get("channel"), "severity": str(f.get("severity") or "medium").lower(), "fingerprint": f.get("finding_key") or f.get("fingerprint"), "asset_ref": page, "url": page, "owner_audit": f.get("owner_audit")})
    status = str(out.get("status") or "").strip().lower()
    complete = status == "ok" and not _flag(out.get("truncated"))
    fetched = [str(p["url"]) for p in pages if p.get("url") and str(p.get("fetched")).strip().lower() != "false"]
    summary = str(out.get("summary") or out.get("render_note") or f"Checked {len(fetched)} of {len(pages)} pages.")
    mapped = {"crm_run_id": out.get("crm_run_id"), "findings": rows, "summary": summary, "complete": complete, "checked": fetched}
    if status in ("error", "failed"):
        mapped["status"] = "error"
        mapped["reason"] = str(out.get("render_note") or out.get("summary") or "The agent reported an error.")
    return mapped
