"""Approval chains: the eight Marketing chains are seeded in Approval settings, two with their people and six waiting for a name (asks A6-2, A7-3, A10-2, C25-5, C27-1, D40, D41-2, D43-2).

Revision ID: 851
Revises: 850
Create Date: 2026-11-18

Writes into the existing store (sourcing_settings.event_sweeps -> content_approval_chains); no new table. Hunt list (C25-5): Avinash, John, Rakesh. Ad copy (C27-1): Vaisakh, Avinash, Raghav.
Every other chain is one visible step nobody holds yet (role "named_answerer", label ending "nobody named yet"), so it shows on "Needs a person" until an admin names someone.
A person is found by first name among active teammates; no match or more than one match leaves that step unfilled in the same way. A kind that already has steps is never touched.
Idempotent. Downgrade removes only the kinds whose steps still all carry this migration's marker. Placeholder number: Build renumbers it onto its train.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "851"
down_revision = "850"
branch_labels = None
depends_on = None

KEY, MARK = "content_approval_chains", "seed-920"
UNFILLED_ROLE = "named_answerer"
# kind -> (what it is for, steps: first names in order, or empty for one step nobody holds yet)
CHAINS: dict[str, tuple[str, list[str]]] = {
    "hunt_list": ("Hunt list", ["Avinash", "John", "Rakesh"]),
    "ad_copy": ("Ad copy", ["Vaisakh", "Avinash", "Raghav"]),
    "review_ask": ("Review ask", []),
    "community_answer": ("Community answer", []),
    "listing": ("Listing", []),
    "advocacy_ask": ("Reference approval", []),
    "invite": ("Invite", []),
}


def plan(current: dict, people: dict[str, list[str]]) -> dict:
    """The chains with the missing kinds added. ``people`` maps a first name to the ids of active teammates who have it."""
    out = dict(current)
    for kind, (label, names) in CHAINS.items():
        if out.get(kind):
            continue
        if not names:
            out[kind] = [{"label": f"{label} approval (nobody named yet)", "approver_id": None, "role": UNFILLED_ROLE, "optional": False, "stage": 1, "seed": MARK}]
            continue
        steps = []
        for first in names:
            found = people.get(first, [])
            if len(found) == 1:
                steps.append({"label": f"{label}: {first}", "approver_id": found[0], "role": None, "optional": False, "stage": 1, "seed": MARK})
            else:
                steps.append({"label": f"{label}: {first} (nobody named yet)", "approver_id": None, "role": UNFILLED_ROLE, "optional": False, "stage": 1, "seed": MARK})
        out[kind] = steps
    return out


def unseed(current: dict) -> dict:
    return {k: v for k, v in current.items() if not (v and all(s.get("seed") == MARK for s in v) and k in CHAINS)}


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT event_sweeps FROM sourcing_settings WHERE id = 1")).first()
    if row is None:
        return
    stored = dict(row[0] or {})
    people = {}
    for first in {n for _, names in CHAINS.values() for n in names}:
        ids = bind.execute(sa.text("SELECT id FROM users WHERE is_active AND lower(name) LIKE lower(:p)"), {"p": first + "%"}).scalars().all()
        people[first] = [str(i) for i in ids]
    stored[KEY] = plan(dict(stored.get(KEY) or {}), people)
    bind.execute(sa.text("UPDATE sourcing_settings SET event_sweeps = CAST(:v AS jsonb) WHERE id = 1"), {"v": json.dumps(stored)})


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT event_sweeps FROM sourcing_settings WHERE id = 1")).first()
    if row is None:
        return
    stored = dict(row[0] or {})
    stored[KEY] = unseed(dict(stored.get(KEY) or {}))
    bind.execute(sa.text("UPDATE sourcing_settings SET event_sweeps = CAST(:v AS jsonb) WHERE id = 1"), {"v": json.dumps(stored)})
