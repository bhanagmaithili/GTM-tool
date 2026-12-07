"""Sorting a reply: pure functions, no database. Three checks in order; the first that matches decides.

1. A BOUNCE: a delivery failure report from a mail system, read by its status code. Fixed rules, no AI.
2. AN AUTOMATIC reply: the standard auto-reply headers, a known auto-reply subject, a no-reply or ticketing sender. Fixed rules, no AI.
3. A REAL reply: the quoted earlier email and the signature are cut off, and one label is given with a confidence and the sentence it rests on.

The label comes from ``LABELLER`` when an AI labeller is registered there (a function of the new text that returns a Label). Until one is, plain phrase rules label it, and they never claim more than 70% for a positive reply, so nothing becomes a lead by itself on a guess:
a person sorts it. A clear removal or a clear "not interested" is read with high confidence, because those have fixed wording."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from email.utils import parseaddr

from gtm.modules.sequences import inbound

LABELS = ("interested", "meeting", "question", "not_now", "not_interested", "remove", "wrong_person", "unclear")
AUTO_THRESHOLD = 85  # an Interested or Meeting label at this confidence or above makes the lead by itself
_STATUS = re.compile(r"\b([245])\.(\d{1,3})\.(\d{1,3})\b")
_NO_REPLY = re.compile(r"(?:^|[._-])(?:no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|notifications?|bounces?)(?:[._@-]|$)", re.I)
_TICKETING = ("zendesk", "freshdesk", "servicenow", "helpscout", "jira", "intercom", "salesforce-support", "ticket")
_AUTO_SUBJECT = ("automatic reply", "auto reply", "auto-reply", "autoreply", "auto:", "out of office", "out of the office", "ooo:", "abwesenheit", "automatische antwort", "réponse automatique", "respuesta automática", "risposta automatica")
_LEFT = re.compile(r"(?:no longer (?:with|at|employed)|has left (?:the company|\w+)|have left (?:the company|\w+)|is no longer|left the company|ya no (?:trabaja|está))", re.I)
_CONTACT = re.compile(r"(?i:please\s+)?(?i:contact|reach out to|email|get in touch with)\s+([A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2})")  # a name starts with a capital: "email access" names no one
_QUOTED_ON = re.compile(r"^\s*(?:on .{5,200}wrote:|-{2,}\s*original message\s*-{2,}|from:\s.+|le .{5,200}a écrit\s*:|am .{5,200}schrieb .*:)\s*$", re.I)
_SIGNATURE = re.compile(r"^\s*(?:--\s*$|sent from my |get outlook for |regards,?$|best,?$|thanks,?$|thank you,?$|cheers,?$)", re.I)


@dataclass(frozen=True)
class Label:
    label: str
    confidence: int  # 0 to 100
    basis: str  # the sentence it rests on
    by: str = "rules"  # rules or ai


@dataclass(frozen=True)
class Verdict:
    check: str  # bounce, auto or real
    kind: str
    label: Label | None = None
    away_until: date | None = None
    note: str | None = None
    names: str | None = None  # an out-of-office that names someone else to contact


LABELLER: Callable[[str], Label] | None = None  # the AI labeller, once one is connected: text in, Label out


def address(value: str | None) -> str:
    return parseaddr(value or "")[1].lower()


def bounce_kind(text: str) -> str:
    """hard_bounce (the address does not exist), soft_bounce (temporary, or the mailbox is full) or our_side (we were blocked: a deliverability problem with the sending mailbox)."""
    lowered = (text or "").lower()
    codes = [(int(a), int(b), int(c)) for a, b, c in _STATUS.findall(text or "")]
    if any(a == 5 and b == 7 for a, b, _ in codes) or (5, 4, 5) in codes or "daily user sending limit" in lowered or "sending limit exceeded" in lowered or "blocked as spam" in lowered:
        return "our_side"
    if any(code in {(5, 1, 1), (5, 1, 2), (5, 1, 10), (5, 2, 1)} for code in codes) or any(p in lowered for p in ("user unknown", "no such user", "does not exist", "address not found", "recipient not found", "mailbox disabled")):
        return "hard_bounce"
    return "soft_bounce"  # 4.x.x, 5.2.2 (mailbox full) and anything we cannot read: logged only, never a removal on a guess


def is_automatic(headers: dict[str, str], subject: str, sender: str) -> bool:
    h = {k.lower(): (v or "").lower() for k, v in (headers or {}).items()}
    if h.get("auto-submitted", "no").strip() not in ("", "no") or "x-autoreply" in h or "x-autorespond" in h or h.get("precedence", "").strip() in ("auto_reply", "bulk", "list"):
        return True
    title = (subject or "").lower().strip()
    if any(title.startswith(p) or p in title for p in _AUTO_SUBJECT):
        return True
    local = (sender or "").lower()
    return bool(_NO_REPLY.search(local) or any(t in local.rpartition("@")[2] for t in _TICKETING))


def auto_kind(text: str, subject: str, today: date) -> tuple[str, date | None, str | None]:
    """(kind, back on, the person it names): left_company, ooo (with a return date when it says one) or ooo_other (names someone else), else auto_other (a ticket receipt and the like)."""
    body = f"{subject}\n{text}"
    if _LEFT.search(body):
        return "left_company", None, None
    looks_like_ooo = any(p in (subject or "").lower() or p in (text or "").lower() for p in ("out of office", "out of the office", "away from the office", "on leave", "on vacation", "on holiday", "automatic reply", "auto-reply", "abwesenheit"))
    if looks_like_ooo:
        named = _CONTACT.search(text or "")
        back = inbound.return_date(body, today)
        if named and named.group(1).lower() not in {"me", "us", "our", "the"}:
            return "ooo_other", back, named.group(1).strip()
        return "ooo", back, None
    return "auto_other", None, None


def new_text(text: str) -> str:
    """Only what the person wrote: quoted lines, the quoted earlier email ("On ... wrote:") and everything under it, and the signature are cut."""
    kept: list[str] = []
    for line in (text or "").replace("\r", "").split("\n"):
        if _QUOTED_ON.match(line) or _SIGNATURE.match(line):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()


def preview(text: str) -> str:
    return " ".join([ln.strip() for ln in text.split("\n") if ln.strip()][:2])[:300]


_RULES: tuple[tuple[str, re.Pattern[str], int], ...] = (
    ("remove", re.compile(r"(remove me|unsubscribe|stop (?:emailing|sending|contacting)|take me off|do not (?:contact|email)|don'?t (?:contact|email)|opt me out)", re.I), 95),
    ("not_interested", re.compile(r"(not interested|no(?:t)? thanks|no thank you|not a priority|not for us|not looking|we(?:'re| are) (?:all set|good)|pass on this)", re.I), 90),
    ("not_now", re.compile(r"(not (?:right )?now|reach out (?:again )?in|circle back|next (?:quarter|year|month)|in q[1-4]\b|after the (?:holidays|new year)|later this year|revisit)", re.I), 80),
    ("wrong_person", re.compile(r"(wrong person|not the right person|right person (?:to|for)|talk to .{2,40} instead|reach out to .{2,40} instead|i(?:'m| am) not (?:the )?(?:one|owner)|forward(?:ed|ing)? (?:this )?to|please contact .{2,40})", re.I), 70),
    ("meeting", re.compile(r"(does \w+day work|schedule a (?:call|meeting|demo)|book a (?:time|call|slot)|set up a (?:call|time)|let'?s (?:meet|connect|talk|chat)|available (?:on|for|at)|send (?:me )?(?:a )?(?:calendar|invite)|how about (?:\w+day|tomorrow|next week))", re.I), 70),
    ("interested", re.compile(r"(interested|sounds (?:good|great|interesting)|tell me more|love to (?:learn|hear|chat)|happy to (?:chat|talk|connect)|send (?:me )?more|would like to (?:learn|know|see)|yes,? please)", re.I), 65),
    ("question", re.compile(r"(\?|pricing|how much|how does|what (?:is|does|are))", re.I), 60),
)


def _sentence(text: str, hit: re.Match[str]) -> str:
    start = max(text.rfind(".", 0, hit.start()), text.rfind("\n", 0, hit.start()), text.rfind("?", 0, hit.start()), -1) + 1
    ends = [i for i in (text.find(c, hit.end()) for c in ".\n?!") if i != -1]
    return text[start : (min(ends) + 1 if ends else len(text))].strip()[:300]


def label_by_rules(text: str) -> Label:
    for name, pattern, confidence in _RULES:
        if hit := pattern.search(text):
            return Label(name, confidence, _sentence(text, hit), "rules")
    return Label("unclear", 40, (text.strip().split("\n")[0] if text.strip() else "")[:300], "rules")


def label_of(text: str) -> Label:
    """The AI labeller's label when one is connected and gives a known label; otherwise the phrase rules."""
    if LABELLER is not None:
        try:
            found = LABELLER(text)
            if found.label in LABELS:
                return Label(found.label, max(0, min(100, found.confidence)), found.basis[:300], "ai")
        except Exception:  # noqa: BLE001 - a labeller that fails must never lose the reply: the rules read it instead
            pass
    return label_by_rules(text)


def classify(*, sender: str, subject: str, headers: dict[str, str], text: str, today: date, is_bounce_report: bool) -> Verdict:
    """The three checks in order. ``is_bounce_report`` is the mail system's own judgement (a mailer-daemon sender)."""
    if is_bounce_report:
        kind = bounce_kind(text)
        return Verdict("bounce", kind, note={"hard_bounce": "The address does not exist.", "soft_bounce": "A temporary failure: logged only.", "our_side": "We were blocked: a deliverability problem with the sending mailbox."}[kind])
    if is_automatic(headers, subject, sender):
        kind, back, names = auto_kind(text, subject, today)
        return Verdict("auto", kind, away_until=back, names=names, note={"ooo": "Out of office" + (f" until {back:%d %b}." if back else "."), "ooo_other": f"Out of office; they name {names} as the contact.", "left_company": "No longer with the company.", "auto_other": "An automatic reply: logged only."}[kind])
    return Verdict("real", "reply", label_of(new_text(text)))
