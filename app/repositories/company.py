"""
Company repository.

Adds domain-based lookup and a cascade-delete method that respects FK order.
All raw SQL logic that previously lived in app/routes/companies.py lives here.
"""
import re
from typing import Optional
from uuid import UUID

from sqlalchemy import cast as sa_cast, func, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

# Common corporate suffixes that should not block dedupe.
# Stripped from the END of names during normalization, longest-first so
# "Pvt Ltd" wins over "Ltd" alone.
_NAME_SUFFIXES = (
    "pvt ltd", "private limited", "p ltd",
    "technologies", "technology", "solutions", "systems", "labs",
    "software", "services", "consulting", "group", "holdings",
    "global", "international", "corporation", "incorporated",
    "company", "limited", "corp", "inc", "llc", "ltd", "gmbh", "ag", "sa", "bv",
)
# Common public TLDs that show up when someone pastes a domain into the name field.
_NAME_TLDS = (".com", ".io", ".ai", ".co", ".org", ".net", ".in", ".uk", ".eu", ".de")


def _normalize_company_name(name: str) -> str:
    """Aggressive normalization for dedupe: strip TLDs, suffixes, punctuation."""
    s = (name or "").strip().lower().rstrip(" .,")
    if not s:
        return ""
    # Strip a trailing TLD-as-suffix BEFORE collapsing punctuation, so
    # "zywave.com" -> "zywave" rather than getting eaten as " com".
    for tld in _NAME_TLDS:
        if s.endswith(tld):
            s = s[: -len(tld)]
            break
    # Collapse remaining punctuation so "Pvt. Ltd" matches the "pvt ltd" suffix.
    s = re.sub(r"[.,]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    # Strip suffixes iteratively in case of compounds like "Foo Solutions Inc"
    changed = True
    while changed:
        changed = False
        s = s.rstrip(" .,")
        for suf in _NAME_SUFFIXES:
            # Match suffix optionally followed by punctuation (handles "Inc.", "Pvt.")
            if s.endswith(" " + suf) or s.endswith(" " + suf + "."):
                idx = s.rfind(" " + suf)
                s = s[:idx].rstrip(" .,")
                changed = True
                break
    return re.sub(r"[^a-z0-9]+", "", s)

from app.models.company import Company, INACTIVE_ACCOUNT_STATUSES
from app.models.user import User
from app.repositories.base import BaseRepository


def _user_is_admin(user: User) -> bool:
    """Support real User rows and lightweight authenticated-user stand-ins."""
    explicit = getattr(user, "is_admin", None)
    if explicit is not None:
        return bool(explicit)
    return str(getattr(user, "role", "")).lower() == "admin"


def company_visibility_filter(user_id: UUID, is_admin: bool, include_disabled: bool = False):
    """All teammates can browse every live account; list filters handle parked records."""
    return Company.deleted_at.is_(None)


def can_see_company(company: Company, user: User) -> bool:
    """Every authenticated teammate can open any account outside the trash."""
    return company.deleted_at is None


def _normalize_domain(domain: str) -> str:
    """Lower-cased, whitespace- and scheme-stripped domain key.

    Matches how callers persist domains (e.g. the upload paths lowercase and
    strip ``https://``/``www.``) so the dedup key the unique index is built on
    (``lower(domain)``) lines up with what we compare against here.
    """
    s = (domain or "").strip().lower()
    if not s:
        return ""
    s = s.replace("https://", "").replace("http://", "")
    if s.startswith("www."):
        s = s[4:]
    return s.split("/")[0].strip()


async def get_or_create_company_by_domain(
    session: AsyncSession,
    domain: str,
    defaults: Optional[dict] = None,
) -> tuple[Company, bool]:
    """Case-insensitive dedup on ``domain``. Returns ``(company, created)``.

    Mirrors ``app.repositories.contact.get_or_create_contact_by_email``: the
    single funnel for "create a company keyed by its domain" so no path can mint
    a duplicate-domain row. Safe under the unique index on ``lower(domain)``
    (migration 083): if a concurrent writer (or a path that skipped the
    pre-lookup) already inserted the same domain, the nested-savepoint insert
    hits the constraint, we roll back ONLY that savepoint (not the caller's
    transaction) and re-fetch the winning row. Callers get the existing company
    instead of an IntegrityError.

    Note: companies carry a BEFORE INSERT trigger requiring a
    ``sourcing_batch_id`` — callers that create must pass one via ``defaults``.
    A blank/whitespace domain is rejected (a company must have a real domain
    key); callers without a domain should build the row themselves.
    """
    normalized = _normalize_domain(domain)
    if not normalized:
        raise ValueError("get_or_create_company_by_domain requires a non-empty domain")

    fields = {k: v for k, v in (defaults or {}).items() if k != "domain"}

    async def _fetch() -> Optional[Company]:
        # Alias-aware + live-only, mirroring CompanyRepository.get_by_domain:
        # an alias hit must return the existing account, not mint a duplicate
        # under a domain the account already legitimately owns.
        res = await session.execute(
            select(Company)
            .where(
                Company.deleted_at.is_(None),
                or_(
                    func.lower(Company.domain) == normalized,
                    func.coalesce(
                        Company.additional_domains, sa_cast("[]", JSONB)
                    ).op("@>")(func.jsonb_build_array(normalized)),
                ),
            )
            .order_by((func.lower(Company.domain) == normalized).desc())
            .limit(1)
        )
        return res.scalars().first()

    existing = await _fetch()
    if existing is not None:
        return existing, False

    company = Company(domain=normalized, **fields)
    try:
        async with session.begin_nested():
            session.add(company)
            await session.flush()
        return company, True
    except IntegrityError:
        existing = await _fetch()
        if existing is not None:
            return existing, False
        raise


class CompanyRepository(BaseRepository[Company]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Company, session)

    @staticmethod
    def visible_to(user: User, *, include_disabled: bool = False):
        """Base select for ANY user-facing company query.

        If you reach for a bare select(Company) in an endpoint, that is the
        bug — see unscoped_for_background_job for the deliberate exception.
        """
        return select(Company).where(
            company_visibility_filter(
                user.id,
                _user_is_admin(user),
                include_disabled=include_disabled,
            )
        )

    @staticmethod
    def unscoped_for_background_job(reason: str):
        """Every company, no ownership gate. Background/system work only."""
        if not reason.strip():
            raise ValueError("An unscoped company query requires a reviewable reason")
        return select(Company)

    @staticmethod
    def _slugify_alias(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
        return slug or "account"

    async def generate_unique_email_cc_alias(self, name: str, *, exclude_id: Optional[UUID] = None) -> str:
        """Mirrors DealRepository.generate_unique_email_cc_alias, keyed on Company."""
        base = self._slugify_alias(name)
        candidate = base
        suffix = 2

        while True:
            stmt = select(Company.id).where(Company.email_cc_alias == candidate)
            if exclude_id:
                stmt = stmt.where(Company.id != exclude_id)
            existing = (await self.session.execute(stmt)).first()
            if not existing:
                return candidate
            candidate = f"{base}-{suffix}"
            suffix += 1

    async def ensure_email_cc_alias(self, company: Company) -> Company:
        """Lazily generate + persist a Zippy ID (email_cc_alias) if missing.

        Called from GET /api/v1/companies/{id} rather than at row creation,
        since almost every company already existed before this field was
        added. A no-op (no extra write) once the alias is set.
        """
        if company.email_cc_alias:
            return company
        company.email_cc_alias = await self.generate_unique_email_cc_alias(company.name or "account")
        return await self.save(company)

    async def get_by_domain(self, domain: str) -> Optional[Company]:
        # lower() on both sides: the unique index is on lower(domain), so an
        # exact-case miss here followed by an insert dies on IntegrityError.
        # Alias-aware: a domain that is another live account's alias
        # (additional_domains) resolves to that account — rebrands keep
        # matching (ceridian.com finds the Dayforce account). Primary-domain
        # match wins over an alias match. Soft-deleted rows never match.
        normalized = (domain or "").strip().lower()
        result = await self.session.execute(
            select(Company)
            .where(
                Company.deleted_at.is_(None),
                or_(
                    func.lower(Company.domain) == normalized,
                    func.coalesce(
                        Company.additional_domains, sa_cast("[]", JSONB)
                    ).op("@>")(func.jsonb_build_array(normalized)),
                ),
            )
            .order_by((func.lower(Company.domain) == normalized).desc())
            .limit(1)
        )
        return result.scalars().first()

    async def get_by_name(self, name: str) -> Optional[Company]:
        """Case-insensitive, whitespace-trimmed name lookup over LIVE accounts.

        Used for import/manual-add dedupe: a match on a soft-deleted or
        merged-away account would attach prospects (and backfill orphans) to
        an account nobody can see, and silently skip creating the new one.
        """
        result = await self.session.execute(
            select(Company).where(
                Company.deleted_at.is_(None),
                func.lower(func.trim(Company.name)) == name.strip().lower(),
            )
        )
        return result.scalars().first()

    async def get_by_normalized_name(
        self,
        name: str,
        *,
        incoming_domain: Optional[str] = None,
        visible_to: Optional[User] = None,
    ) -> Optional[Company]:
        """
        Looser fallback used by importers to prevent placeholder-domain duplicates.
        Compares names with corporate suffixes / TLDs / punctuation stripped, so
        "zywave.com" matches "zywave", "OpenGov" matches "OpenGov Inc.", etc.
        Only call AFTER get_by_domain and get_by_name miss.

        Two guards keep fuzziness from becoming wrong-account links (both are
        confirmed prod failure modes of the old first-match-wins version):

        - ``incoming_domain``: when the caller KNOWS the record's domain, a
          candidate whose real (non-placeholder) domain differs is a DIFFERENT
          company no matter how similar the normalized names are — skip it.
        - Ambiguity: if more than one distinct company normalizes to the same
          key ("Apex Solutions" / "Apex Systems" / "Apex" all normalize to
          "apex"), there is no safe pick — return None and let the caller
          create/leave-unlinked rather than guess.
        """
        target = _normalize_company_name(name)
        if not target:
            return None
        normalized_incoming = _normalize_domain(incoming_domain or "")
        # Pull a small candidate set by first 3 normalized chars to keep it cheap;
        # then normalize in Python for the equality check.
        prefix = target[:3]
        stmt = (
            self.visible_to(visible_to, include_disabled=True)
            if visible_to is not None
            else self.unscoped_for_background_job(
                "company import dedupe has no requesting user"
            )
        )
        result = await self.session.execute(
            stmt.where(
                # Live accounts only, for the same reason as get_by_name.
                Company.deleted_at.is_(None),
                func.lower(Company.name).like(f"{prefix}%"),
            )
        )
        matches: list[Company] = []
        for candidate in result.scalars().all():
            if _normalize_company_name(candidate.name or "") != target:
                continue
            candidate_domain = _normalize_domain(candidate.domain or "")
            if (
                normalized_incoming
                and candidate_domain
                and not candidate_domain.endswith(".unknown")
                and candidate_domain != normalized_incoming
            ):
                continue
            matches.append(candidate)
        if len(matches) == 1:
            return matches[0]
        return None

    async def delete_with_cascade(self, company_id: UUID, *, commit: bool = True) -> None:
        """Hard-delete a company with its deals, prospects and every dependent.

        See record_purge.purge_company for the order and what survives (a
        deal's activity that names a contact elsewhere stays on that contact).
        ``commit=False`` lets a bulk wipe delete many accounts in ONE
        transaction instead of half-finishing when one fails.
        """
        from app.services.record_purge import purge_company

        await purge_company(self.session, company_id)
        if commit:
            await self.session.commit()
