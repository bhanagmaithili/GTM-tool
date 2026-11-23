"""Account Research's Import accounts: a list of company name and domain, previewed, then queued for review. The section is the tab it is launched from."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.sourcing import import_accounts
from gtm.modules.sourcing.import_schemas import SourcingImportAccountsIn, SourcingImportDone, SourcingImportPreview
from gtm.modules.sourcing.vocabulary import may_review
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing/import", tags=["sourcing"])


def _require(actor: Actor, section: str) -> None:
    """Whoever may review that section's sourcing, and admins (who may review every section)."""
    if not may_review(actor.can, section):
        raise Forbidden("Importing accounts takes reviewing this sourcing section.")


@router.post("/preview", response_model=SourcingImportPreview)
async def preview_account_import(body: SourcingImportAccountsIn, session: DbSession, actor: CurrentActor) -> SourcingImportPreview:
    """How each row would be handled: new, near-duplicate, existing account (skipped), invalid domain or repeated in the list. Reads only."""
    _require(actor, body.section)
    return await import_accounts.preview(session, body, utc_now_naive().date())


@router.post("", response_model=SourcingImportDone)
async def import_sourcing_accounts(body: SourcingImportAccountsIn, session: DbSession, actor: CurrentActor) -> SourcingImportDone:
    """Put the importable rows in the section's review queue, marked Imported. Approving one there makes the account and starts the normal flow. No caps."""
    _require(actor, body.section)
    return await import_accounts.commit(session, body, actor.user_id, actor.name, utc_now_naive())
