"""Who a rule reaches (spec 10.3): owner AE, else SDR, else the fallback list with "needs an owner on priority"."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSettingsRecord
from gtm.modules.notifications.settings import clean_emails


@dataclass
class Audience:
    """Each address with why it's here, in order."""

    people: dict[str, str] = field(default_factory=dict)

    def add(self, email: str | None, why: str) -> None:
        cleaned = (email or "").strip().lower()
        if cleaned and cleaned not in self.people:
            self.people[cleaned] = why


def _reach(spec: dict[str, Any], details: dict[str, Any], settings: NotificationSettingsRecord) -> Audience:
    found = Audience()
    owner, ae = details.get("owner"), details.get("ae")
    fallback = clean_emails(settings.fallback_emails)
    if spec.get("owner"):
        if owner:
            found.add(owner["email"], owner.get("why") or ("You own this." if owner.get("role") == "ae" else "You're the SDR, and there's no AE on this."))
            # An owner AE's SDR too, where the event names one (spec 48.6: a high-intent alert reaches both).
            if details.get("sdr"):
                found.add(details["sdr"]["email"], "You're the SDR on this.")
        else:
            for email in fallback:
                found.add(email, "Nobody owns this, and you're on the fallback list.")
    if spec.get("ae"):
        if ae:
            found.add(ae["email"], "You're the AE on this deal.")
        else:
            for email in fallback:
                found.add(email, "This deal has no AE, and you're on the fallback list.")
    if spec.get("reviewers"):
        reviewers = settings.partner_reviewers if details.get("section") == "partner" else settings.sales_reviewers
        for email in clean_emails(reviewers):
            found.add(email, "You review this sourcing section.")
    if spec.get("attendees"):
        for email in clean_emails(details.get("attendees")):
            found.add(email, "You're going to this event.")
    if spec.get("approvers"):
        for email in clean_emails(details.get("approvers")):
            found.add(email, "You're asked to answer this approval request.")
    if spec.get("copied"):
        for email in clean_emails(details.get("copied")):
            found.add(email, "You're copied on this approval request.")
    if spec.get("fallback"):
        for email in fallback:
            found.add(email, "You're on the fallback list.")
    for email in clean_emails(spec.get("emails")):
        found.add(email, "This rule names you.")
    for email in clean_emails(spec.get("exclude")):
        found.people.pop(email, None)
    # Named by the event itself, so a rule's exclude list doesn't take them off: they asked to hear (Settings → Agents & Workflows).
    for email in clean_emails(details.get("also_tell")):
        found.add(email, "You asked to hear when a provider fails.")
    return found


def recipients(rule: NotificationRuleRecord, details: dict[str, Any], settings: NotificationSettingsRecord) -> Audience:
    return _reach(rule.recipients or {}, details, settings)


def tagged(rule: NotificationRuleRecord, details: dict[str, Any], settings: NotificationSettingsRecord) -> list[str]:
    return list(_reach(rule.tags or {}, details, settings).people)


def mention_or_name(email: str | None, name: str, settings: NotificationSettingsRecord | None) -> str:
    """A real Google Chat mention only when Settings has the person's numeric Chat ID (Settings → Notifications → Google Chat ID): Chat notifies on <users/NUMERIC_ID> only, so
    an email in that place shows as plain text and notifies nobody. Without an ID the person is named in plain words, so it never looks like a tag that failed."""
    found = ((settings.chat_user_ids if settings is not None else None) or {}).get((email or "").strip().lower()) or ""
    found = found.strip().removeprefix("users/")
    return f"<users/{found}>" if found.isdigit() else name


def mention(email: str, settings: NotificationSettingsRecord) -> str:
    """Google Chat's mention syntax, by the person's Google account email unless Settings has their Chat ID."""
    return f"<users/{(settings.chat_user_ids or {}).get(email) or email}>"
