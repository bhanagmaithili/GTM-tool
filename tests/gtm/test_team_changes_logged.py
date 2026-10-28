"""Settings → Team writes through the classic /api/v1/auth/users endpoints. The access log promises "permission and
teammate changes", so adding, changing and removing a teammate are logged like a permission change; and removing one
for good is for admins only, as the Team screen and the "Manage teammates" permission say."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.api.v1.endpoints import auth as users
from app.core.exceptions import ForbiddenError
from app.models.user import User, UserUpdate
from tests.gtm.factories import make_user


async def _manager(db_session) -> User:
    """John, the sales head: an AE given "Manage teammates" for himself."""
    john = await make_user(db_session, role="ae", name="John Sales")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'manage_users', true)"), {"u": john})
    return await db_session.get(User, john)


async def _log(db_session, target) -> list[tuple[str, str]]:
    rows = await db_session.execute(text("SELECT action, summary FROM access_events WHERE target_id = :t ORDER BY occurred_at"), {"t": str(target)})
    return [(row.action, row.summary) for row in rows]


async def test_adding_changing_and_deactivating_a_teammate_go_in_the_access_log(db_session):
    john = await _manager(db_session)

    added = await users.create_user(users.SeedUserPayload(email="Priya@Beacon.test", name="Priya Rao", role="sdr"), db_session, john)
    await users.update_user(added.id, UserUpdate(role="ae"), db_session, john)
    await users.update_user(added.id, UserUpdate(is_active=False), db_session, john)
    await users.update_user(added.id, UserUpdate(is_active=False), db_session, john)  # nothing changed: nothing logged

    log = await _log(db_session, added.id)
    assert [action for action, _ in log] == ["user_created", "user_updated", "user_updated"]
    assert "Priya Rao" in log[0][1] and "SDR" in log[0][1].upper()
    assert "sdr" in log[1][1] and "ae" in log[1][1] and "deactivated" in log[2][1].lower()
    actors = (await db_session.execute(text("SELECT DISTINCT actor_id FROM access_events WHERE target_id = :t"), {"t": str(added.id)})).scalars().all()
    assert actors == [john.id]


async def test_only_admins_remove_a_teammate_for_good_and_it_is_logged(db_session):
    john = await _manager(db_session)
    sam = await make_user(db_session, role="sdr", name="Sam Rep")

    with pytest.raises(ForbiddenError):
        await users.delete_user(sam, db_session, john)
    assert await db_session.get(User, sam) is not None

    admin = await db_session.get(User, await make_user(db_session, role="admin", name="Ada Admin"))
    await users.delete_user(sam, db_session, admin)

    db_session.expunge_all()
    assert await db_session.get(User, sam) is None
    log = await _log(db_session, sam)
    assert [action for action, _ in log] == ["user_deleted"] and "Sam Rep" in log[0][1]
