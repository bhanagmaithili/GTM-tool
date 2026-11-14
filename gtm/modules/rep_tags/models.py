"""The three tag tables. A tag on an account reaches its people by lookup (service.py), so nothing is copied onto them."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class TagRecord(Base):
    __tablename__ = "rep_tags"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(40))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    # The workspace the tag was made in (523): a Partnerships tag is never offered in Sales and the reverse. Not an ORM-scoped table: queries filter with mine().
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # First seen with a deactivated owner: a private tag goes 30 days after that (sweep.py); a shared one stays.
    orphaned_at: Mapped[datetime | None] = mapped_column(DateTime)


class TagLinkRecord(Base):
    """The tag is on this account, or on this person (exactly one of them)."""

    __tablename__ = "rep_tag_links"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tag_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rep_tags.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TagExclusionRecord(Base):
    """This person doesn't carry the tag its account has. Kept when the account tag goes, so re-applying it can ask."""

    __tablename__ = "rep_tag_exclusions"

    tag_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rep_tags.id", ondelete="CASCADE"), primary_key=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
