"""The older routes that start a lookup follow the same admins-only rule as the v2 ones (Rakesh, 15 Nov)."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.v1.endpoints import contacts, tasks
from app.core.dependencies import lookup_admin_only
from app.core.exceptions import ForbiddenError
from gtm.platform import view_as


def _request(viewed_by=None):
    return SimpleNamespace(state=SimpleNamespace(impersonated_by=viewed_by) if viewed_by else SimpleNamespace())


def _user(is_admin: bool):
    return SimpleNamespace(id=uuid4(), is_admin=is_admin, role="admin" if is_admin else "sdr")


def test_an_admin_or_an_admin_viewing_as_a_rep_passes_and_a_rep_is_told_plainly():
    lookup_admin_only(_request(), _user(True), view_as.RE_ENRICH_ADMINS)
    lookup_admin_only(_request(viewed_by=uuid4()), _user(False), view_as.RE_ENRICH_ADMINS)
    with pytest.raises(ForbiddenError, match="Only an admin can re-enrich. Ask an admin to look this up."):
        lookup_admin_only(_request(), _user(False), view_as.RE_ENRICH_ADMINS)


class _Session:
    def __init__(self, found):
        self.found = found

    async def get(self, _model, _id):
        return self.found


@pytest.mark.parametrize("action", sorted(tasks.RE_ENRICH_ACTIONS))
async def test_a_rep_cant_do_a_suggested_re_enrich_task(action):
    task = SimpleNamespace(id=uuid4(), task_type="system", source="system", recommended_action=action)
    with pytest.raises(ForbiddenError, match="Only an admin can re-enrich"):
        await tasks.accept_task(task.id, _request(), _Session(task), _user(False))


async def test_other_suggested_tasks_are_not_touched_by_the_rule(monkeypatch):
    task = SimpleNamespace(id=uuid4(), task_type="system", source="system", recommended_action="retry_contact_call")
    monkeypatch.setattr(tasks, "_can_manage_task", lambda *_: False)
    with pytest.raises(ForbiddenError, match="Only the assigned user or an admin can act on this task"):
        await tasks.accept_task(task.id, _request(), _Session(task), _user(False))


async def test_a_rep_cant_run_the_old_paid_address_check():
    with pytest.raises(ForbiddenError, match="Only an admin can validate an email."):
        await contacts.enrich_contact(uuid4(), _request(), _Session(None), _user(False))
