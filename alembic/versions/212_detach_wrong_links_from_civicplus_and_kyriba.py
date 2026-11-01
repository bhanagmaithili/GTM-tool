"""Take the other accounts' people, meetings and mail off CivicPlus and Kyriba.

Revision ID: 212
Revises: 211
Create Date: 2026-11-01

Migration 211's repair, for the two other deals that carry another account's stakeholders, once Rakesh asked for it:
CivicPlus (17 of its 20 stakeholders are Gainsight's contacts, "not intentional" in his words) and Kyriba (a BillTrust
and a Zellis contact). Engagement already ignores them (``gtm.modules.engagement.store``); this repairs what the other
screens still show, and stops the mail and meetings they bring from being filed on these deals.

Same shape and the same journal discipline as 211, with the one difference engagement now has: a contact filed under
another account still counts when their address is on the deal account's own domains or aliases (Alight's VP sits under
Strada with an alight.com address), so it is only removed if its address is somewhere else too.

  1. Stakeholders who are a teammate, or another account's with an address off the account's domains, are removed.
  2. Meetings linked to the deal that no one from the account is on are unlinked (deal and company cleared), unless
     someone linked them by hand. Expected: none on either deal; it is here so the repair is whole.
  3. Emails filed on the deal by an automatic writer (gmail_sync, personal_email_sync) lose the deal if their contact is
     a teammate or another account's (same domain exception), or if they have no contact and no address of the account;
     tl;dv's own records lose it only with a meeting step 2 unlinked. (A tl;dv record whose meeting stays on the deal
     keeps it even when its primary contact is another account's: it carries the transcript the deal is read from.)
  4. stakeholder_count is recounted.

Every row changed is journaled first (``*_backup_212``) and downgrade puts it back. Other deals, ``deal_cycle_meetings``
and ``last_activity_at`` are left alone, as in 211.
"""

from alembic import op

revision = "212"
down_revision = "211"
branch_labels = None
depends_on = None

DEALS = (
    "19e82fa0-8153-4315-9eb6-b976d8f0b2a1",  # CivicPlus
    "b0bb00ad-1043-492b-8749-77cf17e69cf0",  # Kyriba
)

_OUR_DOMAINS = "('beacon.li', 'beaconli.com', 'beaconli.co', 'beaconai.co')"
_TEST_PROSPECT = r"'^[^+@]+\+(testprospect[0-9]*|tp[0-9]+)@beacon\.li$'"


def _ours(email: str) -> str:
    """SQL: the address is on Beacon's own domains and isn't someone playing a buyer (gtm.platform.domains.is_ours)."""
    domain = f"split_part(lower({email}), '@', 2)"
    return f"(({domain} IN {_OUR_DOMAINS} OR {domain} LIKE 'beaconli.%') AND lower({email}) !~ {_TEST_PROSPECT})"


def _on_domains(address_domain: str) -> str:
    """SQL: the domain is one of the account's, or a subdomain of one (needs the ``acct`` CTE)."""
    return f"EXISTS (SELECT 1 FROM unnest(acct.domains) dm WHERE {address_domain} = dm OR {address_domain} LIKE '%.' || dm)"


def _acct(deal: str) -> str:
    """CTEs: the deal's company, and that company's real domains and aliases (none for a '.unknown' placeholder)."""
    return f"""
        deal AS (SELECT id, company_id FROM deals WHERE id = '{deal}'),
        acct AS (
            SELECT ARRAY(
                SELECT x FROM (
                    SELECT regexp_replace(lower(btrim(coalesce(c.domain, ''))), '^www\\.', '') AS x
                    UNION ALL
                    SELECT regexp_replace(lower(btrim(v)), '^www\\.', '')
                      FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(c.additional_domains) = 'array'
                                                          THEN c.additional_domains ELSE '[]'::jsonb END) v
                ) s WHERE x <> '' AND x NOT LIKE '%.unknown') AS domains
              FROM deal d LEFT JOIN companies c ON c.id = d.company_id)"""


def upgrade_statements(deal: str) -> list[str]:
    return [*_tables(), *_repair(deal)]


def _tables() -> list[str]:
    return [
        """CREATE TABLE IF NOT EXISTS meeting_link_backup_212 (
               meeting_id uuid PRIMARY KEY, prior_deal_id uuid, prior_company_id uuid, external_source_id text,
               title text, created_at timestamp NOT NULL DEFAULT now())""",
        """CREATE TABLE IF NOT EXISTS activity_detach_backup_212 (
               activity_id uuid PRIMARY KEY, prior_deal_id uuid, created_at timestamp NOT NULL DEFAULT now())""",
        """CREATE TABLE IF NOT EXISTS deal_contact_detach_backup_212 (
               deal_id uuid, contact_id uuid, role text, added_at timestamp,
               created_at timestamp NOT NULL DEFAULT now(), PRIMARY KEY (deal_id, contact_id))""",
    ]


def _repair(deal: str) -> list[str]:
    return [
        # 1. Stakeholders who are a teammate, or another account's with an address off the account's domains.
        f"""
        WITH {_acct(deal)},
        doomed AS (
            SELECT dc.deal_id, dc.contact_id, dc.role, dc.added_at
              FROM deal_contacts dc
              JOIN deal ON deal.id = dc.deal_id
              JOIN contacts c ON c.id = dc.contact_id, acct
             WHERE (c.email IS NOT NULL AND {_ours("c.email")})
                OR (c.company_id IS NOT NULL AND deal.company_id IS NOT NULL AND c.company_id <> deal.company_id
                    AND NOT (c.email LIKE '%@%' AND {_on_domains("split_part(lower(c.email), '@', 2)")}))
        ), saved AS (
            INSERT INTO deal_contact_detach_backup_212 (deal_id, contact_id, role, added_at)
            SELECT deal_id, contact_id, role, added_at FROM doomed
            ON CONFLICT (deal_id, contact_id) DO NOTHING
            RETURNING contact_id
        )
        DELETE FROM deal_contacts dc USING doomed d WHERE dc.deal_id = d.deal_id AND dc.contact_id = d.contact_id""",
        # 2. Meetings linked to the deal that nobody from the account is on.
        f"""
        WITH {_acct(deal)},
        people AS (
            SELECT dc.contact_id::text AS contact_id, lower(c.email) AS email
              FROM deal_contacts dc JOIN contacts c ON c.id = dc.contact_id WHERE dc.deal_id = '{deal}'
        ), doomed AS (
            SELECT m.id, m.deal_id, m.company_id, m.external_source_id, left(coalesce(m.title, ''), 200) AS title
              FROM meetings m, acct
             WHERE m.deal_id = '{deal}' AND m.manually_linked IS NOT TRUE AND cardinality(acct.domains) > 0
               AND EXISTS (
                   SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(m.attendees) = 'array' THEN m.attendees ELSE '[]'::jsonb END) a
                    WHERE a->>'email' LIKE '%@%' AND NOT {_ours("a->>'email'")})
               AND NOT EXISTS (
                   SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(m.attendees) = 'array' THEN m.attendees ELSE '[]'::jsonb END) a
                    WHERE a->>'email' LIKE '%@%' AND NOT {_ours("a->>'email'")}
                      AND (lower(a->>'email') IN (SELECT email FROM people)
                           OR a->>'contact_id' IN (SELECT contact_id FROM people)
                           OR {_on_domains("split_part(lower(a->>'email'), '@', 2)")}))
        )
        INSERT INTO meeting_link_backup_212 (meeting_id, prior_deal_id, prior_company_id, external_source_id, title)
        SELECT id, deal_id, company_id, external_source_id, title FROM doomed
        ON CONFLICT (meeting_id) DO NOTHING""",
        """
        UPDATE meetings m SET deal_id = NULL, company_id = NULL, updated_at = now()
          FROM meeting_link_backup_212 b WHERE m.id = b.meeting_id AND m.deal_id = b.prior_deal_id""",
        # 3. Activities filed on the deal by an automatic writer that aren't the account's.
        f"""
        WITH {_acct(deal)},
        doomed AS (
            SELECT act.id, act.deal_id
              FROM activities act JOIN deal ON deal.id = act.deal_id JOIN contacts c ON c.id = act.contact_id, acct
             WHERE act.deal_id = '{deal}' AND act.source IN ('gmail_sync', 'personal_email_sync')
               AND ((c.email IS NOT NULL AND {_ours("c.email")})
                    OR (c.company_id IS NOT NULL AND deal.company_id IS NOT NULL AND c.company_id <> deal.company_id
                        AND NOT (c.email LIKE '%@%' AND {_on_domains("split_part(lower(c.email), '@', 2)")})))
            UNION
            SELECT act.id, act.deal_id
              FROM activities act, acct
             WHERE act.deal_id = '{deal}' AND act.contact_id IS NULL AND act.type = 'email'
               AND act.source IN ('gmail_sync', 'personal_email_sync') AND cardinality(acct.domains) > 0
               AND NOT EXISTS (
                   SELECT 1 FROM regexp_matches(lower(coalesce(act.email_from, '') || ' ' || coalesce(act.email_to, '') || ' '
                                                      || coalesce(act.email_cc, '') || ' ' || coalesce(act.email_bcc, '')),
                                                '@([a-z0-9.-]+)', 'g') AS found(hit)
                    WHERE {_on_domains("found.hit[1]")})
            UNION
            SELECT act.id, act.deal_id
              FROM activities act JOIN meeting_link_backup_212 b
                ON act.external_source_id IN ('tldv:meeting:' || b.external_source_id, 'tldv:transcript:' || b.external_source_id)
             WHERE act.deal_id = '{deal}' AND act.source = 'tldv'
        ), saved AS (
            INSERT INTO activity_detach_backup_212 (activity_id, prior_deal_id)
            SELECT id, deal_id FROM doomed
            ON CONFLICT (activity_id) DO NOTHING
            RETURNING activity_id
        )
        UPDATE activities act SET deal_id = NULL FROM doomed WHERE act.id = doomed.id""",
        # 4. stakeholder_count is denormalized; step 1 changed the truth underneath it.
        f"""
        UPDATE deals d SET stakeholder_count = (SELECT count(*) FROM deal_contacts dc WHERE dc.deal_id = d.id)
         WHERE d.id = '{deal}' AND d.stakeholder_count IS DISTINCT FROM (SELECT count(*) FROM deal_contacts dc WHERE dc.deal_id = d.id)""",
    ]


def downgrade_statements() -> list[str]:
    return [
        """INSERT INTO deal_contacts (deal_id, contact_id, role, added_at)
           SELECT deal_id, contact_id, role, added_at FROM deal_contact_detach_backup_212
           ON CONFLICT DO NOTHING""",
        """UPDATE activities act SET deal_id = b.prior_deal_id
             FROM activity_detach_backup_212 b WHERE act.id = b.activity_id AND act.deal_id IS NULL""",
        """UPDATE meetings m SET deal_id = b.prior_deal_id, company_id = b.prior_company_id, updated_at = now()
             FROM meeting_link_backup_212 b WHERE m.id = b.meeting_id AND m.deal_id IS NULL""",
        """UPDATE deals d SET stakeholder_count = (SELECT count(*) FROM deal_contacts dc WHERE dc.deal_id = d.id)
            WHERE d.id IN (SELECT DISTINCT deal_id FROM deal_contact_detach_backup_212)""",
        "DROP TABLE IF EXISTS deal_contact_detach_backup_212",
        "DROP TABLE IF EXISTS activity_detach_backup_212",
        "DROP TABLE IF EXISTS meeting_link_backup_212",
    ]


def upgrade() -> None:
    for statement in _tables():
        op.execute(statement)
    for deal in DEALS:
        for statement in _repair(deal):
            op.execute(statement)


def downgrade() -> None:
    for statement in downgrade_statements():
        op.execute(statement)
