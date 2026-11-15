"""Marketing workspace W2b: ownership, partner-only exclusion and search follow the workspace, not "not Partnerships".

Marketing owns programs, not contacts (D5), keeps partner-only companies out of its own lists (D2), and searches only its own
carried rows. Sales and Partnerships read exactly as before: each test pins both.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import column, table
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import global_search
from gtm.modules.accounts import partner_only
from gtm.modules.myday import no_campaign, ownership, sources
from gtm.modules.prospects import repo as prospects_repo
from gtm.modules.sequences import owners, preview
from gtm.platform import workspace


def _sql(clause) -> str:
    return str(clause.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


@pytest.fixture
def at():
    """Work in one workspace for a moment, then back in Sales."""
    session = SimpleNamespace(info={})

    def go(name: str):
        workspace.scope(session, name)
        return session

    yield go
    workspace.scope(session, workspace.SALES)


col = column("company_id")
tag = column("workspace")


@pytest.mark.parametrize("name", workspace.WORKSPACES)
def test_partner_only_companies_stay_out_of_every_list_but_partnerships(at, name):
    at(name)
    clause = _sql(partner_only.outside_partner_only(col))
    assert (clause == "true") == (name == workspace.PARTNER)


@pytest.mark.parametrize("name", workspace.WORKSPACES)
def test_search_reads_the_workspaces_own_carried_rows_except_in_sales(at, name):
    at(name)
    clause = _sql(global_search._partnerships_only(tag))
    assert (clause == "true") == (name == workspace.SALES)


@pytest.mark.asyncio
async def test_marketing_sequences_resolve_nobody_as_the_owner(at):
    contact, account = SimpleNamespace(company_id=None), SimpleNamespace()
    assert await owners.owners_here(at(workspace.SALES), contact, account) == (contact, account)
    assert await owners.owners_here(at(workspace.MARKETING), contact, account) == (owners.NOBODY, owners.NOBODY)


def test_a_marketing_sequence_previews_on_no_sales_person():
    assert _sql(preview._of_sequence(SimpleNamespace(workspace=workspace.MARKETING))) == "false"
    assert _sql(preview._of_sequence(SimpleNamespace(workspace=workspace.SALES))) != "false"


@pytest.mark.parametrize("name", workspace.WORKSPACES)
def test_whose_prospect_it_is_is_nobodys_in_marketing_only(at, name):
    at(name)
    me = [uuid.uuid4()]
    assert (_sql(prospects_repo._owned_by(me)) == "false") == (name == workspace.MARKETING)
    assert (_sql(sources.owned_by(me[0])) == "false") == (name == workspace.MARKETING)


@pytest.mark.parametrize("name", workspace.WORKSPACES)
def test_my_day_follow_ups_belong_to_nobody_in_marketing_only(name):
    scope = ownership.Scope(me=uuid.uuid4(), partner=name == workspace.PARTNER, past_demo=(), now=datetime(2026, 11, 15), marketing=name == workspace.MARKETING)
    contacts = table("contacts", column("company_id"), column("sdr_id"), column("assigned_to_id"))
    assert (_sql(scope.followups(contacts)) == "false") == (name == workspace.MARKETING)


@pytest.mark.asyncio
async def test_marketing_has_no_campaign_less_accounts_to_chase(at):
    found = await no_campaign.for_rep(at(workspace.MARKETING), uuid.uuid4())
    assert (found.workspace, found.none_yet, found.not_enrolled) == (workspace.MARKETING, 0, 0)
