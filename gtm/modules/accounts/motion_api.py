"""Changing an account's Sales motion by hand: admins and the account's AE (accounts/motion.py)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.accounts import service
from gtm.modules.accounts.schemas import AccountDetail, MotionChangeIn
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter()


@router.patch("/{account_id}/motion", response_model=AccountDetail)
async def change_account_motion(account_id: uuid.UUID, body: MotionChangeIn, session: DbSession, actor: CurrentActor) -> AccountDetail:
    """Change the account's Sales motion (M1 Enterprise, M2 Mid-market & SMB, M4 Support automation). Admins and the account's AE only; it is logged and stays."""
    return await service.change_motion(session, actor, account_id, body.motion, body.reason)
