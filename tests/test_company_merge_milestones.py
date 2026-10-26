"""Merging accounts that both reached a stage milestone (B2).

company_stage_milestones is UNIQUE(company_id, milestone_key), and the merge
bulk re-pointed the loser's milestones onto the winner, so any two accounts
that had both, say, booked a demo could never be merged (IntegrityError,
uncaught: 500).
"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.models.company import Company
from app.models.company_stage_milestone import CompanyStageMilestone
from app.services import company_lifecycle


def _milestone(company_id, key, at, **extra):
    return CompanyStageMilestone(
        id=uuid4(), company_id=company_id, milestone_key=key, first_reached_at=at, **extra
    )


class _Session:
    """Answers the two milestone SELECTs, records every statement."""

    def __init__(self, winner_rows, loser_rows):
        self._selects = [winner_rows, loser_rows]
        self.sql: list[str] = []
        self.added: list = []

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        rows = self._selects.pop(0) if sql.lstrip().startswith("SELECT") and self._selects else []
        return SimpleNamespace(rowcount=len(rows), scalars=lambda: SimpleNamespace(all=lambda: rows))

    def add(self, obj):
        self.added.append(obj)


async def test_shared_milestone_keeps_one_row_with_the_earlier_date():
    winner = Company(id=uuid4(), name="Dayforce", domain="dayforce.com")
    loser = Company(id=uuid4(), name="Ceridian", domain="ceridian.com")
    winner_demo = _milestone(winner.id, "demo_scheduled", datetime(2026, 6, 1), source="stage_move")
    loser_deal = uuid4()
    loser_demo = _milestone(loser.id, "demo_scheduled", datetime(2026, 3, 1), source="deal_created", deal_id=loser_deal)
    loser_poc = _milestone(loser.id, "poc_agreed", datetime(2026, 4, 1))
    session = _Session([winner_demo], [loser_demo, loser_poc])

    moved = await company_lifecycle.merge_companies(session, winner, loser)

    # The duplicate is deleted BEFORE the re-point, so the unique key holds.
    delete_index = next(i for i, sql in enumerate(session.sql) if sql.startswith("DELETE FROM company_stage_milestones"))
    repoint_index = next(i for i, sql in enumerate(session.sql) if sql.startswith("UPDATE company_stage_milestones SET company_id"))
    assert delete_index < repoint_index
    # The loser reached the demo first, so the surviving row carries its date
    # and provenance; its POC milestone simply moves over.
    assert winner_demo.first_reached_at == datetime(2026, 3, 1)
    assert winner_demo.deal_id == loser_deal
    assert winner_demo.source == "deal_created"
    assert moved["milestones_deduplicated"] == 1


async def test_winner_keeps_its_own_date_when_it_was_first():
    winner = Company(id=uuid4(), name="A", domain="a.com")
    loser = Company(id=uuid4(), name="B", domain="b.com")
    winner_demo = _milestone(winner.id, "demo_scheduled", datetime(2026, 1, 1), source="stage_move")
    loser_demo = _milestone(loser.id, "demo_scheduled", datetime(2026, 5, 1), source="deal_created")
    session = _Session([winner_demo], [loser_demo])

    await company_lifecycle.merge_companies(session, winner, loser)

    assert winner_demo.first_reached_at == datetime(2026, 1, 1)
    assert winner_demo.source == "stage_move"


async def test_merge_endpoint_turns_a_constraint_clash_into_a_409(monkeypatch):
    from app.api.v1.endpoints import account_sourcing

    winner = Company(id=uuid4(), name="A", domain="a.com")
    loser = Company(id=uuid4(), name="B", domain="b.com")
    monkeypatch.setattr(account_sourcing.CompanyRepository, "get_or_raise", AsyncMock(side_effect=[winner, loser]))
    clash = IntegrityError("UPDATE", {}, Exception("duplicate key value violates unique constraint"))
    monkeypatch.setattr(company_lifecycle, "merge_companies", AsyncMock(side_effect=clash))
    session = MagicMock()
    session.rollback = AsyncMock()

    with pytest.raises(HTTPException) as exc:
        await account_sourcing.merge_sourced_company(
            winner.id, account_sourcing.CompanyMergeRequest(source_company_id=loser.id),
            SimpleNamespace(name="Admin", email="admin@beacon.li"), session,
        )

    assert exc.value.status_code == 409
    session.rollback.assert_awaited_once()
