"""View as: superadmins monitor the team, so they aren't asked why; admins say why. Both are logged."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.api.v1.endpoints import auth
from app.core.exceptions import ValidationError
from app.models.user import User
from tests.gtm.factories import make_user


async def _log(db_session, target) -> list[str]:
    rows = await db_session.execute(text("SELECT summary FROM access_events WHERE action = 'view_as' AND target_id = :t ORDER BY occurred_at"), {"t": str(target)})
    return list(rows.scalars())


async def test_a_superadmin_views_as_someone_without_a_reason_and_an_admin_still_gives_one(db_session):
    sam = await make_user(db_session, role="sdr", name="Sam Rep")
    boss = await db_session.get(User, await make_user(db_session, role="superadmin", name="Sarthak Boss"))
    admin = await db_session.get(User, await make_user(db_session, role="admin", name="Ada Admin"))

    viewed = await auth.impersonate_user(auth.ImpersonateRequest(user_id=sam), db_session, boss)
    assert viewed.token and viewed.user.id == sam

    with pytest.raises(ValidationError):
        await auth.impersonate_user(auth.ImpersonateRequest(user_id=sam), db_session, admin)
    await auth.impersonate_user(auth.ImpersonateRequest(user_id=sam, reason="Checking her pipeline"), db_session, admin)

    assert await _log(db_session, sam) == ["Viewed as Sam Rep", "Viewed as Sam Rep: Checking her pipeline"]
