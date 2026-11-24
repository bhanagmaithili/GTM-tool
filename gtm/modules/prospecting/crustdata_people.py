"""Crustdata as the third place a person is looked up, after MoltSets and Apollo (the chain is gtm/modules/enrichment/crustdata_fill.py).

A person with a LinkedIn address goes straight to contact enrich (business email, phone). Without one, they are found by name and company domain (people search, 0.03 a result
plus 0.1 for the company filter) or, when only an email is known, by that email (identify, 1 a match). Contact enrich is an Enterprise feature: a key refused on it (403) is
remembered on the source (``denied``) and the lookup carries on without it, so a self-serve key still fills LinkedIn addresses.
Every credit the calls were charged is added to ``spent`` (the X-Credits-Used header; the documented price when Crustdata reports none).
"""
from __future__ import annotations

import re
from typing import Any

from gtm.integrations.crustdata import MAX_BATCH, CrustdataClient, CrustdataError
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects.commands import PersonFacts

# What Crustdata's documentation says each call costs, used only when a reply carries no X-Credits-Used.
PRICE = {"search": 0.43, "search_result": 0.43, "enrich_contact": 1.0, "identify": 1.0, "contact_email": 1.0, "contact_phone": 2.0, "enrich": 1.0}
_URL = "social_handles.professional_network_identifier.profile_url"
# The paths this key may receive (probed 24 Nov: basic_profile.first_name / last_name are refused; the name comes as basic_profile.name and is split here). A path refused later is dropped and remembered (denied_paths).
_FIELDS = ["basic_profile.name", "experience.employment_details.current.title", "experience.employment_details.current.seniority_level", _URL]
_VERIFIED = {"deliverable", "verified", "valid"}
SEARCH_LIMIT = 5


_SENIORITY = {"c suite": "c_suite", "cxo": "c_suite", "vice president": "vp", "vp": "vp", "svp": "vp", "evp": "vp", "owner": "owner", "founder": "founder", "partner": "partner", "head": "head", "director": "director", "manager": "manager", "senior": "senior", "entry": "entry", "intern": "intern"}


def seniority_of(level: Any) -> str | None:
    """Crustdata's seniority wording as one of the CRM's own (Apollo's list); anything else is left out rather than guessed."""
    from gtm.modules.prospecting.people_sources import SENIORITIES

    found = _SENIORITY.get(" ".join(str(level or "").replace("_", " ").replace("-", " ").lower().split()))
    return found if found in SENIORITIES else None


def profile_extras(person: dict[str, Any]) -> dict[str, Any]:
    """What a person answer holds that has no column: the companies they worked at before (kept with the raw answer)."""
    experience = person.get("experience") if isinstance(person.get("experience"), dict) else {}
    details = experience.get("employment_details") if isinstance(experience.get("employment_details"), dict) else {}
    past = [str(p.get("company_name") or p.get("name") or "").strip() for p in details.get("past") or [] if isinstance(p, dict)]
    return {"past_companies": [name for name in dict.fromkeys(past) if name]}


def _first(values: Any) -> dict[str, Any] | None:
    return next((v for v in values if isinstance(v, dict)), None) if isinstance(values, list) else None


def _split(name: str | None) -> tuple[str | None, str | None]:
    parts = (name or "").split()
    return (parts[0], " ".join(parts[1:]) or None) if parts else (None, None)


def facts_from_crustdata(person: dict[str, Any]) -> PersonFacts:
    """One person as Crustdata shows them (a search profile or an enrich ``person_data``, with ``contact`` when contact enrich was asked) in the CRM's shape.

    The email is the first BUSINESS address (a personal one is never used for outreach); it counts as verified only when Crustdata says it is deliverable.
    """
    basic = person.get("basic_profile") if isinstance(person.get("basic_profile"), dict) else {}
    first, last = basic.get("first_name"), basic.get("last_name")
    if not first and not last:
        first, last = _split(basic.get("name"))
    contact = person.get("contact") if isinstance(person.get("contact"), dict) else {}
    business = next((e for e in (contact.get("business_emails") or []) if isinstance(e, dict) and e.get("email")), None)
    phones = [p for p in (contact.get("phone_numbers") or []) if isinstance(p, str) and p.strip()]
    handles = person.get("social_handles") if isinstance(person.get("social_handles"), dict) else {}
    network = handles.get("professional_network_identifier") if isinstance(handles.get("professional_network_identifier"), dict) else {}
    experience = person.get("experience") if isinstance(person.get("experience"), dict) else {}
    details = experience.get("employment_details") if isinstance(experience.get("employment_details"), dict) else {}
    current = _first(details.get("current"))
    return PersonFacts(
        first_name=first, last_name=last, title=basic.get("current_title") or (current or {}).get("title"),
        email=(business or {}).get("email"), email_verified=bool(business) and str(business.get("status") or "").lower() in _VERIFIED,
        seniority=seniority_of((current or {}).get("seniority_level")), phone=phones[0] if phones else None, linkedin_url=network.get("profile_url"), provider_id=str(person["crustdata_person_id"]) if person.get("crustdata_person_id") is not None else None,
    )  # fmt: skip


class CrustdataPeople:
    name = "crustdata"
    is_demo = False

    def __init__(self, client: CrustdataClient) -> None:
        self._client = client
        self.spent = 0.0  # credits charged by this source's calls so far
        self.denied: set[str] = set()  # endpoints this key was refused on ("contact")
        self.out_of_credits = False  # the last refusal was a 402: the account has no credits left
        self.denied_paths: set[str] = set()  # people-search field paths this key was refused on, left out of every later search
        self.refused_urls: set[str] = set()  # LinkedIn addresses Crustdata itself refused as malformed (found by splitting a refused request)
        self.denied_enrich: set[str] = set()  # person-enrich field groups refused ("contact": no business email through person enrich)
        self.shares: dict[str, float] = {}  # profile URL -> that person's share of a person-enrich request's credits
        self._contact: dict[str, tuple[dict[str, Any] | None, float]] = {}  # profile URL -> (that person's contact data or None, their share of the batch's credits)

    def _charge(self, credits: float | None, estimate: float) -> None:
        self.spent += credits if credits is not None else estimate

    async def _search(self, filters: dict[str, Any], limit: int) -> Any:
        """A people search for the fields this key may receive; a 403 that names a refused path drops it (and any path inside it) and asks again at once (a refused call is free), remembering it for the run.
        Raises CrustdataError when nothing droppable is named, or the URL field itself is refused."""
        while True:
            fields = [f for f in _FIELDS if not any(f == d or f.startswith(d + ".") or d.startswith(f + ".") for d in self.denied_paths)]
            try:
                return await self._client.person_search(filters, fields=fields, limit=limit)
            except CrustdataError as error:
                new = {d for d in error.denied_fields if any(f == d or f.startswith(d + ".") or d.startswith(f + ".") for f in fields)} if error.status == 403 else set()
                if not new or any(_URL == d or _URL.startswith(d + ".") for d in new):  # nothing droppable named, or the one field a search is for
                    raise
                self.denied_paths |= new

    async def _find(self, first_name: str, last_name: str, domain: str) -> list[dict[str, Any]]:
        conditions = [
            {"field": "basic_profile.name", "type": "(.)", "value": f"{first_name} {last_name}".strip()},
            {"field": "experience.employment_details.current.company_website_domain", "type": "=", "value": domain},
        ]
        reply = await self._search({"op": "and", "conditions": conditions}, SEARCH_LIMIT)
        self._charge(reply.credits, PRICE["search"])
        profiles = reply.data.get("profiles") if isinstance(reply.data, dict) else None
        return [p for p in profiles or [] if isinstance(p, dict)]

    async def _fetch_contacts(self, urls: list[str], want: frozenset[str]) -> None:
        """One contact-enrich request (up to 25 addresses); each person's answer is kept with their share of the credits the request was charged. Raises CrustdataError."""
        reply = await self._client.contact_enrich(professional_network_profile_urls=urls, fields=contact_fields(want))
        rows = {str(r.get("matched_on")): r for r in reply.data if isinstance(r, dict)} if isinstance(reply.data, list) else {}
        found = {u: (_first((rows.get(u) or {}).get("matches")) or {}).get("person_data") for u in urls}
        hits = sum(1 for d in found.values() if isinstance(d, dict))
        each = (PRICE["contact_email"] if "email" in want else 0.0) + (PRICE["contact_phone"] if "phone" in want else 0.0)
        total = reply.credits if reply.credits is not None else hits * each
        for url, data in found.items():
            ok = isinstance(data, dict)
            self._contact[url] = (data if ok else None, total / hits if ok and hits else 0.0)

    async def prefetch_contacts(self, urls: list[str], want: frozenset[str]) -> None:
        """Ask for up to 25 people's contact data in ONE request so their lookups find it waiting. A failure is left for each person's own lookup to meet (and report)."""
        fresh = [u for u in dict.fromkeys(urls) if u and u not in self._contact][:MAX_BATCH]
        if not fresh or not contact_fields(want) or "contact" in self.denied:
            return
        try:
            await self._fetch_contacts(fresh, want)
        except CrustdataError as error:
            if error.status == 403:
                self.denied.add("contact")

    async def _contact_of(self, url: str, want: frozenset[str]) -> dict[str, Any] | None:
        if url not in self._contact:
            try:
                await self._fetch_contacts([url], want)
            except CrustdataError as error:
                if error.status != 403:
                    raise  # an error is an error, not "nothing found": the caller logs it and the person is asked again later
                self.denied.add("contact")  # a self-serve key: no email or phone from Crustdata, the rest still stands
                return None
        data, share = self._contact.pop(url)
        self.spent += share
        return data

    async def find_people(self, domain: str, titles: list[str], limit: int) -> list[PersonFacts]:
        """People who work at ``domain`` now with one of ``titles`` (people search, 0.03 a result plus the 0.1 experience charges): name, title and LinkedIn address, no contact data yet.
        Raises ProviderUnavailable when Crustdata refused, ran out of credits or couldn't be reached."""
        current = "experience.employment_details.current"
        conditions: list[dict[str, Any]] = [{"field": f"{current}.company_website_domain", "type": "=", "value": domain}]
        if titles:
            conditions.append({"op": "or", "conditions": [{"field": f"{current}.title", "type": "(.)", "value": title} for title in titles]})
        try:
            reply = await self._search({"op": "and", "conditions": conditions}, max(1, min(limit, 25)))
        except CrustdataError as error:
            self.out_of_credits = error.out_of_credits
            raise ProviderUnavailable(str(error)) from None
        profiles = [p for p in (reply.data.get("profiles") if isinstance(reply.data, dict) else None) or [] if isinstance(p, dict)]
        self._charge(reply.credits, PRICE["search_result"] * len(profiles))
        found = [facts_from_crustdata(p) for p in profiles]
        return [f for f in found if f.first_name and f.linkedin_url]

    async def contact_facts(self, url: str, want: frozenset[str]) -> PersonFacts | None:
        """Business email (and phone when wanted) for one LinkedIn address, from the batch fetched ahead (``prefetch_contacts``) or one request. None when Crustdata has nothing or this key may not."""
        if not want & {"email", "phone"} or "contact" in self.denied:
            return None
        try:
            data = await self._contact_of(url, want)
        except CrustdataError as error:
            self.out_of_credits = error.out_of_credits
            raise ProviderUnavailable(str(error)) from None
        return facts_from_crustdata(data) if isinstance(data, dict) else None

    async def find_profile(self, first_name: str, last_name: str, domain: str | None, email: str | None) -> dict[str, Any] | None:
        """The profile of this person when the CRM has no LinkedIn address for them: a name and company-domain search (0.03 a result plus the experience filter), else identify by email (1 credit).
        The one whose name matches is taken, else the first; the caller's identity guard decides whether it is really them."""
        found: dict[str, Any] = {}
        try:
            if domain:
                profiles = await self._find(first_name, last_name, domain)
                found = next((p for p in profiles if _same_name(p, first_name, last_name)), profiles[0] if profiles else {})
            if not found and email:
                found = await self._identify(email) or {}
        except CrustdataError as error:
            if error.status in (400, 422):
                return None  # a name, domain or email Crustdata won't take: nobody is found for this person, and the rest of the batch goes on
            self.out_of_credits = error.out_of_credits
            raise ProviderUnavailable(str(error)) from None
        return found or None

    async def enrich_profiles(self, urls: list[str], contact: bool = False) -> dict[str, dict[str, Any] | None]:
        """Person enrich for up to 25 LinkedIn addresses in ONE request (1 credit a matched person): title, seniority, past companies and the profile URL. An address with no match (or a redacted person) maps to None and is free.
        With ``contact`` the request also asks the ``contact`` field (+1 credit a person): business emails, and phone numbers when Crustdata has them, through this endpoint although the contact endpoint itself is not allowed.
        A field group refused (403) is dropped and remembered, and the request is asked again. Each matched person's share of what the request was charged is kept in ``shares``."""
        wanted = list(dict.fromkeys(u for u in urls if u))[:MAX_BATCH]
        self.refused_urls = set()
        out: dict[str, dict[str, Any] | None] = {}
        await self._enrich_into(wanted, contact, out)
        return out

    async def _enrich_into(self, wanted: list[str], contact: bool, out: dict[str, dict[str, Any] | None]) -> None:
        """One request for these addresses; when it is refused as malformed (400 or 422) it is split in halves, then single addresses, so the one Crustdata won't take is found (``refused_urls``) and the rest are answered."""
        if not wanted:
            return
        reply = None
        while reply is None:
            groups = ["basic_profile", "experience", *(["contact"] if contact else [])]
            groups = [g for g in groups if g not in self.denied_enrich]
            try:
                reply = await self._client.person_enrich(wanted, fields=groups)
            except CrustdataError as error:
                if error.status in (400, 422):
                    if len(wanted) == 1:
                        self.refused_urls.add(wanted[0])
                        out[wanted[0]] = None
                        return
                    middle = len(wanted) // 2
                    await self._enrich_into(wanted[:middle], contact, out)
                    await self._enrich_into(wanted[middle:], contact, out)
                    return
                refused = ({n.split(".")[0] for n in error.denied_fields} & set(groups)) if error.status == 403 else set()
                if refused and set(groups) - refused:
                    self.denied_enrich |= refused  # one group refused: asked again without it, and not tried again
                    continue
                self.out_of_credits = error.out_of_credits
                raise ProviderUnavailable(str(error)) from None
        rows = {_key(str(r.get("matched_on"))): r for r in reply.data if isinstance(r, dict)} if isinstance(reply.data, list) else {}
        answered: dict[str, dict[str, Any] | None] = {}
        for url in wanted:
            row = rows.get(_key(url)) or {}
            match = _first(row.get("matches")) if row.get("match_status", "matched") == "matched" else None
            data = (match or {}).get("person_data")
            answered[url] = data if isinstance(data, dict) else None
        out.update(answered)
        hits = sum(1 for d in answered.values() if d is not None)
        total = reply.credits if reply.credits is not None else hits * (PRICE["enrich"] + (PRICE["enrich_contact"] if "contact" in groups else 0.0))
        for url, data in answered.items():
            self.shares[url] = total / hits if data is not None and hits else 0.0
        self.spent += total
        return out

    async def _identify(self, email: str) -> dict[str, Any] | None:
        """Who an email belongs to (1 credit a match). A 403 means this key may not use person identify: that is remembered (``denied``) and the step is skipped from then on; it is not a failed lookup."""
        if "identify" in self.denied:
            return None
        try:
            reply = await self._client.person_identify(emails=[email])
        except CrustdataError as error:
            if error.status == 403:
                self.denied.add("identify")
                return None
            raise
        row = _first(reply.data)
        match = _first((row or {}).get("matches"))
        self._charge(reply.credits, PRICE["identify"] if match else 0.0)
        return (match or {}).get("person_data") if match else None

    async def enrich_person(
        self, *, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, phone_webhook_url: str | None = None, want: frozenset[str] = frozenset({"email", "phone", "linkedin_url"})
    ) -> PersonFacts | None:
        """What Crustdata knows of this person for the fields in ``want``, or None. Raises ProviderUnavailable when Crustdata refused, ran out of credits or couldn't be reached."""
        try:
            return await self._look(first_name, last_name, domain, email, linkedin_url, want)
        except CrustdataError as error:
            self.out_of_credits = error.out_of_credits
            raise ProviderUnavailable(str(error)) from None

    async def _look(self, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, want: frozenset[str]) -> PersonFacts | None:
        found: dict[str, Any] = {}
        url = linkedin_url
        if not url and domain:
            profiles = await self._find(first_name, last_name, domain)
            found = next((p for p in profiles if _same_name(p, first_name, last_name)), profiles[0] if profiles else {})
        if not found and not url and email:
            found = await self._identify(email) or {}
        facts = facts_from_crustdata(found) if found else PersonFacts()
        url = url or facts.linkedin_url
        if not url:
            return None
        if want & {"email", "phone"} and "contact" not in self.denied:
            data = await self._contact_of(url, want)
            if isinstance(data, dict):
                got = facts_from_crustdata(data)
                facts = PersonFacts(**{**facts.__dict__, "email": got.email, "email_verified": got.email_verified, "phone": got.phone, "provider_id": facts.provider_id or got.provider_id})
        return PersonFacts(**{**facts.__dict__, "linkedin_url": url}) if (facts.linkedin_url or facts.email or facts.phone or found) else None


_PROFILE_URL = re.compile(r"^(https?://)?([a-z0-9-]+\.)*linkedin\.com/in/[^/?#\s]+/?([?#].*)?$", re.IGNORECASE)


def valid_profile_url(url: str | None) -> bool:
    """A LinkedIn person's profile address (/in/...); a company page, a Sales Navigator link or free text is not."""
    return bool(_PROFILE_URL.match((url or "").strip()))


def _key(url: str) -> str:
    return url.strip().lower().rstrip("/")


def contact_fields(want: frozenset[str] | set[str]) -> list[str]:
    """Only the contact types asked for are requested, so only those are billed (business email 1, phone 2; personal emails are never used and never requested)."""
    return [name for field, name in (("email", "contact.business_emails"), ("phone", "contact.phone_numbers")) if field in want]


def _same_name(profile: dict[str, Any], first_name: str, last_name: str) -> bool:
    facts = facts_from_crustdata(profile)
    return (facts.last_name or "").strip().lower() == (last_name or "").strip().lower() and (facts.first_name or "").strip().lower() == (first_name or "").strip().lower()
