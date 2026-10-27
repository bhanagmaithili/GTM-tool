"""Writing the account brief keeps it on the account, and refuses to keep an empty one."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import intelligence
from app.core.exceptions import NotFoundError


def _session():
    return SimpleNamespace(execute=AsyncMock(), commit=AsyncMock())


async def test_the_brief_is_kept_with_who_wrote_it(monkeypatch):
    company_id, user = uuid4(), SimpleNamespace(id=uuid4(), name="Ada Lovelace")
    monkeypatch.setattr(intelligence, "generate_account_brief", AsyncMock(return_value={"brief": "## Snapshot\nGrowing fast."}))
    session = _session()

    result = await intelligence.write_account_brief(company_id, session, user)

    assert (result["text"], result["generated_by"]) == ("## Snapshot\nGrowing fast.", "Ada Lovelace")
    params = session.execute.await_args.args[1]
    assert params["id"] == company_id
    assert json.loads(params["entry"]) | {"generated_at": None} == {
        "text": "## Snapshot\nGrowing fast.", "generated_at": None, "generated_by_id": str(user.id), "generated_by": "Ada Lovelace",
    }  # fmt: skip
    session.commit.assert_awaited_once()


async def test_no_brief_is_kept_when_the_ai_writes_nothing(monkeypatch):
    monkeypatch.setattr(intelligence, "generate_account_brief", AsyncMock(return_value={"brief": None}))
    session = _session()

    with pytest.raises(HTTPException) as refused:
        await intelligence.write_account_brief(uuid4(), session, SimpleNamespace(id=uuid4(), name="Ada"))

    assert refused.value.status_code == 503
    session.execute.assert_not_awaited()


async def test_a_missing_account_is_not_found(monkeypatch):
    monkeypatch.setattr(intelligence, "generate_account_brief", AsyncMock(return_value={"error": "Company not found"}))

    with pytest.raises(NotFoundError):
        await intelligence.write_account_brief(uuid4(), _session(), SimpleNamespace(id=uuid4(), name="Ada"))
