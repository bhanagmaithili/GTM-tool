"""Approval chains: the seven Marketing chains are seeded in Approval settings with Rakesh's final approvers, in order (asks A6-2, A7-3, A10-2, C25-5, C27-1, D40, D41-2, D43-2).

Revision ID: 920
Revises: 865
Create Date: 2026-11-18

Writes into the existing store (sourcing_settings.event_sweeps -> content_approval_chains); no new table. Approvers, by first name, in order: hunt list Avinash, John, Rakesh; ad copy Vaisakh, Raghav;
review ask and reference approval Harika, Harrsha (Harrsha Chaittanya, spelled with two r's; matched by his email or that exact first name), Raghav (no account-owner step); community answer Harika; listing Vinay, Raghav; invite Abhinav, John, Raghav.
Raghav is a real approving step where listed; no extra non-blocking step is added for him anywhere. Matching is by first name, except Harrsha, who is matched by his email (harrsha@beacon.li) or the exact first name 'Harrsha': exactly one active user or the step waits ("nobody named yet"). A person is found by first name among active teammates; no match or more than one match leaves that
step as one visible step nobody holds yet (role "named_answerer", label ending "nobody named yet"), shown on "Needs a person". A kind that already has steps is never touched.
Idempotent. Downgrade removes only the kinds whose steps still all carry this migration's marker. Placeholder number: Build renumbers it onto its train.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "920"
down_revision = "865"
branch_labels = None
depends_on = None

EMAILS = {"Harrsha": "harrsha@beacon.li"}  # a first name that is spelled unlike the name people use: also matched by email
KEY, MARK = "content_approval_chains", "seed-920"
UNFILLED_ROLE = "named_answerer"
# kind -> (what it is for, approvers: first names in order)
CHAINS: dict[str, tuple[str, list[str]]] = {
    "hunt_list": ("Hunt list", ["Avinash", "John", "Rakesh"]),
    "ad_copy": ("Ad copy", ["Vaisakh", "Raghav"]),
    "review_ask": ("Review ask", ["Harika", "Harrsha", "Raghav"]),
    "advocacy_ask": ("Reference approval", ["Harika", "Harrsha", "Raghav"]),
    "community_answer": ("Community answer", ["Harika"]),
    "listing": ("Listing", ["Vinay", "Raghav"]),
    "invite": ("Invite", ["Abhinav", "John", "Raghav"]),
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
        ids = bind.execute(sa.text("SELECT id FROM users WHERE is_active AND (lower(name) LIKE lower(:p) OR lower(email) = lower(:e))"), {"p": first + "%", "e": EMAILS.get(first, "")}).scalars().all()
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
