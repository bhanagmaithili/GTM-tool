"""Event deliverables: add the six new template items to a tradeshow template that Settings already stores (16 Nov).

Revision ID: 564
Revises: 555
Create Date: 2026-11-16

Data only. The default list in code carries the items; this adds them as rows ONLY when the tradeshow type already has stored rows (stored rows
replace the default) and only the keys that are missing. No other row is touched. None of them is required. The number and parent are
placeholders for Build to renumber on landing.
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "564"
down_revision = "555"
branch_labels = None
depends_on = None

# key, stage, label, group, offset days, owner function
_NEW = [
    ("artwork_to_supplier", "Confirmed", "Submit the artwork to the organiser's supplier (booth backdrop, screens)", "Booth", 21),
    ("screen_content", "Confirmed", "Prepare the content for the booth screens", "Booth", 21),
    ("shipping_cutoff", "Confirmed", "Shipping cut-off date from the organiser: confirm and record it", "Booth", 21),
    ("keynote_details", "Confirmed", "Send keynote and speaker details to the organiser", "Speaking", 30),
    ("pass_registration", "Confirmed", "Register the passes and attendee names", "Travel", 21),
    ("visa_travel_docs", "Confirmed", "Check visas and travel documents for travellers", "Travel", 45),
]


def upgrade() -> None:
    bind = op.get_bind()
    top = bind.execute(sa.text("SELECT max(sort) FROM event_checklist_templates WHERE type = 'tradeshow'")).scalar()
    if top is None:  # no stored rows: the default list in code applies and already has the items
        return
    have = {row[0] for row in bind.execute(sa.text("SELECT key FROM event_checklist_templates WHERE type = 'tradeshow'"))}
    for n, (key, stage, label, group, offset) in enumerate((x for x in _NEW if x[0] not in have), start=1):
        bind.execute(
            sa.text(
                "INSERT INTO event_checklist_templates (id, type, stage, key, label, \"group\", offset_days, owner_function, required, owner_kind, sort, workspace) "
                "VALUES (:id, 'tradeshow', :stage, :key, :label, :group, :offset, 'events', false, 'marketing', :sort, 'sales')"
            ),
            {"id": uuid.uuid4(), "stage": stage, "key": key, "label": label, "group": group, "offset": offset, "sort": top + n},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key, _stage, label, _group, _offset in _NEW:
        bind.execute(sa.text("DELETE FROM event_checklist_templates WHERE type = 'tradeshow' AND key = :key AND label = :label"), {"key": key, "label": label})
