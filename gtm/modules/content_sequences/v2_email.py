"""Newsletter on the Studio v2 workflows (hand H3): the Email Drafter and the Brevo Packager. NEW module beside the ESK pattern (v2_inputs / v2_results / v2_wire): it adds only what those do not do for email, and calls them for the rest.

  * ``build_draft(src)``    the Email Drafter's input (v2_inputs.shape: brief, limits{max_words}, approved_facts, client_permissions), refused before any call when it cannot be built.
  * ``read_draft(result)``  the drafter's answer is NOT ``posts[]`` (that is the social one): ``subject``, ``preheader``, ``body_md``, ``cta{text,url}``, ``word_count``, ``claims_used``, ``open_questions``, ``markers_left`` ->
                            a ``v2_results.DraftOut`` (title = the subject, body = body_md, the rest as readable notes) and ``parts_of`` (subject, preheader, cta) to keep for the packager.
  * ``build_package(src)``  the Brevo Packager's input: subject and preheader come from what the drafter wrote (``src.brief["email"]``) or the brief; sender and list ids from Marketing settings; refused BEFORE the call (nothing spent)
                            when a person still has to give one (each is named), when subject/preheader/name are over their limits, or when the text still carries [to confirm] markers (Studio would block it, after charging).
  * ``read_package(result)`` the package, only if it is a Brevo DRAFT with send false; anything else is blocked. The CRM creates nothing and sends nothing from here.
Pure: no database, no network, nothing sent or spent. Inputs the CRM cannot fill and a person must give: see NEEDS."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from gtm.modules.content_sequences import v2_inputs, v2_results

SUBJECT_MAX, PREHEADER_MAX, NAME_MAX = 70, 110, 60
MARKERS = re.compile(r"\[to confirm\]|\[number to confirm\]|\[S:[^\]]*\]|\bTODO\b", re.I)
NEEDS = {  # input -> where a person gives it ("needs a person" until then)
    "email.subject": "the subject line (the drafter writes one, up to 70 characters; a person may edit it on the piece)",
    "email.preheader": "the preheader (the drafter writes one, up to 110 characters; a person may edit it on the piece)",
    "sender": "the sender name and email: Marketing settings content_brevo_sender (nobody has set it yet)",
    "list_ids": "the Brevo list ids: Marketing settings content_brevo_list_ids (optional for a draft; the person picks the list in Brevo)",
    "cta.destination_url": "the call-to-action link: the channel's Content template link, or the piece's own",
}
Refused = v2_inputs.Refused


@dataclass(frozen=True)
class EmailParts:
    subject: str
    preheader: str
    cta_text: str
    cta_url: str
    word_count: int | None
    problems: list[str] = field(
        default_factory=list
    )  # plain words: a subject or preheader over its limit, markers left

    def stored(self) -> dict[str, Any]:
        """What to keep on the run (brief["email"]) so the packager reads it later: never a secret, only the words."""
        return {
            "subject": self.subject,
            "preheader": self.preheader,
            "cta": {"text": self.cta_text, "url": self.cta_url or None},
        }


def _t(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _words(items: Any) -> list[str]:
    return (
        [
            _t(i.get("claim") if isinstance(i, dict) else i)
            for i in items or []
            if _t(i.get("claim") if isinstance(i, dict) else i)
        ]
        if isinstance(items, list)
        else []
    )


def build_draft(src: v2_inputs.Source) -> dict[str, Any]:
    """The Email Drafter's input. Raises Refused (plain reason, nothing spent) when the brief or the approved facts are not enough."""
    return v2_inputs.shape("email-drafter", src) or {}


def parts_of(result: dict[str, Any] | None) -> EmailParts | None:
    r = result if isinstance(result, dict) else {}
    subject, body = _t(r.get("subject")), _t(r.get("body_md"))
    if not subject or not body:
        return None
    cta = r.get("cta") if isinstance(r.get("cta"), dict) else {}
    problems = []
    if len(subject) > SUBJECT_MAX:
        problems.append(f"The subject is {len(subject)} characters; the limit is {SUBJECT_MAX}.")
    if len(_t(r.get("preheader"))) > PREHEADER_MAX:
        problems.append(f"The preheader is {len(_t(r.get('preheader')))} characters; the limit is {PREHEADER_MAX}.")
    if r.get("markers_left") or MARKERS.search(body):
        problems.append("The text still has [to confirm] markers; they must be resolved before it can be packaged.")
    wc = r.get("word_count")
    return EmailParts(
        subject,
        _t(r.get("preheader")),
        _t(cta.get("text")),
        _t(cta.get("url")),
        wc if isinstance(wc, int) else None,
        problems,
    )


def read_draft(result: dict[str, Any] | None, topic: str | None = None) -> v2_results.DraftOut | None:
    """The drafter's answer as the CRM's draft: title = the subject (else the topic), body = body_md; everything else is one readable notes text (never a check). None when there is no subject and body."""
    parts = parts_of(result)
    if parts is None:
        return None
    r = result or {}
    lines = [f"Subject: {parts.subject}"]
    if parts.preheader:
        lines.append(f"Preheader: {parts.preheader}")
    if parts.cta_text:
        lines.append(
            "Call to action: " + parts.cta_text + (f" ({parts.cta_url})" if parts.cta_url else " (no link yet)")
        )
    if parts.word_count is not None:
        lines.append(f"Length: {parts.word_count} words")
    if claims := _words(r.get("claims_used")):
        lines.append("Claims used: " + "; ".join(claims))
    if questions := _words(r.get("open_questions")):
        lines.append("Open questions: " + "; ".join(questions))
    lines += parts.problems
    if r.get("truncated"):
        lines.append("The draft may be cut off.")
    markers = ["[to confirm]"] if r.get("markers_left") or MARKERS.search(_t(r.get("body_md"))) else []
    return v2_results.DraftOut(
        title=parts.subject or _t(topic),
        body=_t(r.get("body_md")),
        history="\n".join(lines),
        truncated=bool(r.get("truncated")),
        markers_left=markers,
    )


def build_package(src: v2_inputs.Source) -> dict[str, Any]:
    """The Brevo Packager's input (a DRAFT request: the contract's mode is draft and send false, nothing is created or sent by the CRM). Raises Refused naming what a person still has to give."""
    saved = src.brief.get("email") if isinstance(src.brief.get("email"), dict) else {}
    subject = _t(saved.get("subject")) or _t(src.brief.get("subject"))
    preheader = _t(saved.get("preheader")) or _t(src.brief.get("preheader"))
    cta = saved.get("cta") if isinstance(saved.get("cta"), dict) else {}
    old = {**src.old}
    if not _t((old.get("cta") or {}).get("destination_url")) and _t(cta.get("url")):
        old["cta"] = {**(old.get("cta") or {}), "destination_url": _t(cta.get("url"))}
    sender = src.settings.get("brevo_sender") or {}
    asked = [
        k
        for k, have in (
            ("email.subject", subject),
            ("email.preheader", preheader),
            ("sender", _t(sender.get("name")) and "@" in _t(sender.get("email"))),
        )
        if not have
    ]
    if asked:
        raise Refused(
            "Not sent to Studio: a person has to give " + "; ".join(NEEDS[k] for k in asked) + ". Nothing was spent."
        )
    for label, value, limit in (("subject", subject, SUBJECT_MAX), ("preheader", preheader, PREHEADER_MAX)):
        if len(value) > limit:
            raise Refused(
                f"Not sent to Studio: the {label} is {len(value)} characters; the limit is {limit}. Shorten it. Nothing was spent."
            )
    body = _t((old.get("piece") or {}).get("body") or (old.get("piece") or {}).get("body_md"))
    if MARKERS.search(body) or MARKERS.search(subject) or MARKERS.search(preheader):
        raise Refused(
            "Not sent to Studio: the text still has [to confirm] markers; resolve them first (the packager would block it after charging). Nothing was spent."
        )
    ids = src.settings.get("brevo_list_ids")
    settings = {
        **src.settings,
        "brevo_list_ids": [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
        if isinstance(ids, list)
        else None,
    }
    out = (
        v2_inputs.shape(
            "brevo-packager",
            replace(src, brief={**src.brief, "subject": subject, "preheader": preheader}, old=old, settings=settings),
        )
        or {}
    )
    return out


def read_package(
    result: dict[str, Any] | None, status: str | None = None, errors: list[str] | None = None
) -> v2_results.PackageOut:
    """The package, only when it is a Brevo draft that is not to be sent. ``send`` must be exactly False, ``mode`` draft, with subject, sender and html; otherwise blocked with the reason (never stored as a package)."""
    got = v2_results.package_from(result, status, errors)
    p = got.package
    if p is None:
        return got
    if p.get("target") != "brevo":
        return v2_results.PackageOut(None, "The packager's answer is not a Brevo package")
    if p.get("send") is not False or p.get("mode") != "draft":
        return v2_results.PackageOut(
            None, "The package is not a draft with send false: refused. The CRM never sends a newsletter"
        )
    lacking = [
        k
        for k, v in (
            ("subject", p.get("subject")),
            ("sender", (p.get("sender") or {}).get("email")),
            ("htmlContent", p.get("htmlContent")),
            ("name", p.get("name")),
        )
        if not v
    ]
    if lacking:
        return v2_results.PackageOut(None, "The Brevo package is missing " + ", ".join(lacking))
    if len(_t(p.get("name"))) > NAME_MAX:
        return v2_results.PackageOut(
            {**p, "name": _t(p["name"])[:NAME_MAX].rstrip()}, None
        )  # the contract trims to 60; a longer one is cut, never refused
    return got
