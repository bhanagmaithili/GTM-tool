from sqlalchemy.dialects import postgresql

from app.services.marketing_visibility import company_has_sdr_involvement, not_marketing_only_account


def _sql(clause) -> str:
    return str(clause.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_sdr_involvement_covers_account_sdr_prospect_sdr_and_sdr_activity():
    sql = _sql(company_has_sdr_involvement())
    assert "companies.sdr_id IS NOT NULL" in sql          # an SDR assigned on the account
    assert "sdr_id IS NOT NULL" in sql and "contacts_1.sdr_id IS NOT NULL" in sql  # an SDR owns one of its prospects (aliased)
    assert "lower(users.role) = 'sdr'" in sql             # an SDR logged an activity on a prospect
    assert sql.count("EXISTS") == 2


def test_account_lists_keep_regular_accounts_and_worked_marketing_accounts_only():
    sql = _sql(not_marketing_only_account())
    assert "companies.lead_origin IS NULL" in sql
    assert "companies.lead_origin != 'marketing'" in sql
    assert "companies.sdr_id IS NOT NULL" in sql          # the SDR-involvement exception is attached


def test_marked_prospects_never_show_in_default_prospect_lists_but_do_in_the_marketing_view():
    from app.repositories.contact import ContactRepository

    repo = ContactRepository(session=None)
    _base, default_count, _ = repo._filtered_statements()
    default_sql = _sql(default_count.whereclause)
    # Default (Prospecting): a prospect with its own marketing mark is left out.
    assert "contacts.lead_origin IS NULL OR contacts.lead_origin != 'marketing'" in default_sql

    _base, marketing_count, _ = repo._filtered_statements(origin="marketing")
    assert "contacts.lead_origin != 'marketing'" not in _sql(marketing_count.whereclause)

    _base, all_count, _ = repo._filtered_statements(origin="all")
    assert "contacts.lead_origin != 'marketing'" not in _sql(all_count.whereclause)


def test_only_moved_marketing_accounts_can_show_in_account_sourcing():
    from app.services.marketing_visibility import worked_marketing_account

    sql = _sql(worked_marketing_account())
    # A fresh marketing account has no marketing_moved_at, so an SDR assigned to it
    # later never makes it an Account Sourcing account.
    assert "companies.marketing_moved_at IS NOT NULL" in sql
    assert "companies.sdr_id IS NOT NULL" in sql
    assert "companies.marketing_moved_at IS NOT NULL" in _sql(not_marketing_only_account())


def test_accounts_created_from_october_count_as_fresh_marketing_accounts():
    from datetime import datetime

    from app.services.marketing_visibility import FRESH_MARKETING_CUTOFF, worked_marketing_account

    assert FRESH_MARKETING_CUTOFF == datetime(2026, 10, 1)
    sql = _sql(worked_marketing_account())
    # Moved AND created before the cutoff AND an SDR involved: all three are required.
    assert "companies.marketing_moved_at IS NOT NULL" in sql
    assert "companies.created_at < '2026-10-01" in sql
    assert "companies.sdr_id IS NOT NULL" in sql
