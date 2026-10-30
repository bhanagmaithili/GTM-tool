"""The gate every researched account passes before it's inserted (spec 5.2).

An exact domain or name match with something in the CRM is dropped. A near match goes in, flagged, because a person can
tell "Clari" from "Clarivate" and a rule can't. A returning company goes in, linked to its record. The cross-queue check
happens at insert, in ``ingest``, because only one row may exist per domain per section.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from gtm.modules.sourcing.known import SkipList
from gtm.modules.sourcing.names import NEAR_MATCH_MIN, domain_label, near_match, normalize_name, root_domain


@dataclass(frozen=True)
class Passed:
    domain: str
    company_id: uuid.UUID | None = None
    returning: bool = False
    possible_duplicate: bool = False
    duplicate_of_id: uuid.UUID | None = None
    duplicate_of_name: str | None = None


@dataclass(frozen=True)
class Dropped:
    """The ``skipped`` entry on the run log: what was dropped, and the record it matched."""

    domain: str
    company: str
    match: str
    matched_kind: str | None = None
    matched_id: str | None = None
    matched_name: str | None = None
    reason: str = "skipped_duplicate"

    def log(self) -> dict[str, Any]:
        return {
            "domain": self.domain, "company": self.company, "reason": self.reason, "match": self.match,
            "matched_kind": self.matched_kind, "matched_id": self.matched_id, "matched_name": self.matched_name,
        }  # fmt: skip


class Gate:
    """One run's gate over one skip list. The name and domain-label lookups are built once: a run has few accounts, the CRM many records."""

    def __init__(self, skip: SkipList) -> None:
        self._skip = skip
        self._near_names = list(skip.crm_names.items())
        self._labels: dict[str, tuple[str, Any]] = {}
        for domain, found in skip.crm_domains.items():
            label = domain_label(domain)
            if len(label) >= NEAR_MATCH_MIN:
                self._labels.setdefault(label, (domain, found))

    def check(self, domain_value: object, company_value: object) -> Passed | Dropped:
        domain = root_domain(domain_value)
        company = str(company_value or "").strip()
        if not domain:
            return Dropped(str(domain_value or ""), company, "no_domain", reason="skipped_invalid")
        norm = normalize_name(company)

        # A company's own expired history lets it back in; a live hold under another of its names doesn't.
        by_domain = self._skip.crm_domains.get(domain)
        back = self._skip.returning_domains.get(domain)
        if by_domain is None and back is None and norm:
            back = self._skip.returning_names.get(norm)
        if back is not None:
            return Passed(domain, company_id=back.company_id, returning=True)
        if by_domain is not None:
            return Dropped(domain, company, "domain", by_domain.kind, str(by_domain.company_id) if by_domain.company_id else None, by_domain.name)
        by_name = self._skip.crm_names.get(norm) if norm else None
        if by_name is not None:
            return Dropped(domain, company, "name", by_name.kind, str(by_name.company_id) if by_name.company_id else None, by_name.name)

        for known_norm, found in self._near_names:
            if near_match(norm, known_norm):
                return Passed(domain, possible_duplicate=True, duplicate_of_id=found.company_id, duplicate_of_name=found.name)
        same_label = self._labels.get(domain_label(domain))
        if same_label is not None:
            return Passed(domain, possible_duplicate=True, duplicate_of_id=same_label[1].company_id, duplicate_of_name=same_label[1].name)
        return Passed(domain)
