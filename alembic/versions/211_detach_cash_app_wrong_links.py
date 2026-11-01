"""Take the other companies' meetings, mail and people off HighRadius - Cash App.

Revision ID: 211
Revises: 210
Create Date: 2026-11-01

Same defect as migration 124, one deal: a teammate (Rakesh, John, Pravalika) and two Beeline contacts (Teresa Moore,
Mikki Hudson) sat on the deal as stakeholders, so the tl;dv/relink sync followed them there. Read through the app on
2026-11-01, 69 of the 79 meetings linked to it were other companies' (48 Beeline's, 21 from Neurealm, Aris Global,
ServiceNow, Shiseido, OpenGov and a dozen more; the other 10 are HighRadius's own and stay), and the retired Zippy-CC
sync and personal-inbox sync filed other accounts' mail on it (about 119 emails with a timeline row; tl;dv's own records
of the meetings come on top). Only 13 of its 350 emails in 90 days touch a highradius.com address, yet it read 283 from
us and 103 from them and "Engaged". The engagement panel now ignores all of it
(``gtm.modules.engagement.store``); this repairs what the other screens (stakeholders, Meetings and Emails tabs,
timeline, Deal Assistant) still show.

Scoped to this one deal, written as predicates over it rather than lists of ids (the ids were read through the app, not
the database), and conservative the way the engagement rule is: what can't be judged stays.

  1. Stakeholders who are a teammate (Beacon's own addresses; a +testprospect address is outside) or belong to another
     account are removed. Teammates are added to deals for collaboration, but the syncs treat anyone on a deal as the
     account's.
  2. Meetings linked to the deal that no one from the account is on are unlinked (deal and company cleared), unless
     someone linked them by hand. "Someone from the account" is a remaining stakeholder (by contact or email) or anyone
     on the account's domains or aliases. A meeting with nobody outside, or an account with no real domain, stays.
  3. Activities filed on the deal by an automatic writer (gmail_sync, personal_email_sync, tl;dv) lose the deal if their
     contact is a teammate or another account's, if they are an email with no contact and no address of the account, or
     if they are tl;dv's record of a meeting step 2 unlinked. They keep their contact and stay on the timeline.
  4. stakeholder_count is recounted.

Every row changed is journaled first (``*_backup_211``) and downgrade puts it back. The nightly relink will not re-link
the meetings to this deal: its teammates no longer steer a deal, and the Beeline contacts are on no deal now.

What this does not touch: other deals (CivicPlus and Kyriba have the same kind of stakeholders and want a look first),
``deal_cycle_meetings`` rows (tl;dv meetings aren't tracked there), and the deal's ``last_activity_at``, which the task
refresh recomputes from the activities that remain.
"""

from alembic import op

revision = "211"
down_revision = "210"
branch_labels = None
depends_on = None

DEAL = "d7c7c5fe-149c-4d5f-abb0-19d55691adbd"  # HighRadius - Cash App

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
    return [
        """CREATE TABLE IF NOT EXISTS meeting_link_backup_211 (
               meeting_id uuid PRIMARY KEY, prior_deal_id uuid, prior_company_id uuid, external_source_id text,
               title text, created_at timestamp NOT NULL DEFAULT now())""",
        """CREATE TABLE IF NOT EXISTS activity_detach_backup_211 (
               activity_id uuid PRIMARY KEY, prior_deal_id uuid, created_at timestamp NOT NULL DEFAULT now())""",
        """CREATE TABLE IF NOT EXISTS deal_contact_detach_backup_211 (
               deal_id uuid, contact_id uuid, role text, added_at timestamp,
               created_at timestamp NOT NULL DEFAULT now(), PRIMARY KEY (deal_id, contact_id))""",
        # 1. Stakeholders who are a teammate or another account's.
        f"""
        WITH deal AS (SELECT id, company_id FROM deals WHERE id = '{deal}'),
        doomed AS (
            SELECT dc.deal_id, dc.contact_id, dc.role, dc.added_at
              FROM deal_contacts dc
              JOIN deal ON deal.id = dc.deal_id
              JOIN contacts c ON c.id = dc.contact_id
             WHERE (c.email IS NOT NULL AND {_ours("c.email")})
                OR (c.company_id IS NOT NULL AND deal.company_id IS NOT NULL AND c.company_id <> deal.company_id)
        ), saved AS (
            INSERT INTO deal_contact_detach_backup_211 (deal_id, contact_id, role, added_at)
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
        INSERT INTO meeting_link_backup_211 (meeting_id, prior_deal_id, prior_company_id, external_source_id, title)
        SELECT id, deal_id, company_id, external_source_id, title FROM doomed
        ON CONFLICT (meeting_id) DO NOTHING""",
        """
        UPDATE meetings m SET deal_id = NULL, company_id = NULL, updated_at = now()
          FROM meeting_link_backup_211 b WHERE m.id = b.meeting_id AND m.deal_id = b.prior_deal_id""",
        # 3. Activities filed on the deal by an automatic writer that aren't the account's.
        f"""
        WITH {_acct(deal)},
        doomed AS (
            SELECT act.id, act.deal_id
              FROM activities act JOIN deal ON deal.id = act.deal_id JOIN contacts c ON c.id = act.contact_id
             WHERE act.deal_id = '{deal}' AND act.source IN ('gmail_sync', 'personal_email_sync', 'tldv')
               AND ((c.email IS NOT NULL AND {_ours("c.email")})
                    OR (c.company_id IS NOT NULL AND deal.company_id IS NOT NULL AND c.company_id <> deal.company_id))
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
              FROM activities act JOIN meeting_link_backup_211 b
                ON act.external_source_id IN ('tldv:meeting:' || b.external_source_id, 'tldv:transcript:' || b.external_source_id)
             WHERE act.deal_id = '{deal}' AND act.source = 'tldv'
        ), saved AS (
            INSERT INTO activity_detach_backup_211 (activity_id, prior_deal_id)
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
           SELECT deal_id, contact_id, role, added_at FROM deal_contact_detach_backup_211
           ON CONFLICT DO NOTHING""",
        """UPDATE activities act SET deal_id = b.prior_deal_id
             FROM activity_detach_backup_211 b WHERE act.id = b.activity_id AND act.deal_id IS NULL""",
        """UPDATE meetings m SET deal_id = b.prior_deal_id, company_id = b.prior_company_id, updated_at = now()
             FROM meeting_link_backup_211 b WHERE m.id = b.meeting_id AND m.deal_id IS NULL""",
        """UPDATE deals d SET stakeholder_count = (SELECT count(*) FROM deal_contacts dc WHERE dc.deal_id = d.id)
            WHERE d.id IN (SELECT DISTINCT deal_id FROM deal_contact_detach_backup_211)""",
        "DROP TABLE IF EXISTS deal_contact_detach_backup_211",
        "DROP TABLE IF EXISTS activity_detach_backup_211",
        "DROP TABLE IF EXISTS meeting_link_backup_211",
    ]


def upgrade() -> None:
    for statement in upgrade_statements(DEAL):
        op.execute(statement)


def downgrade() -> None:
    for statement in downgrade_statements():
        op.execute(statement)
