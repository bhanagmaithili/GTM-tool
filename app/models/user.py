from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    email: str = Field(index=True, unique=True)
    name: str
    avatar_url: Optional[str] = None
    google_id: str = Field(index=True, unique=True)
    # superadmin | admin | ae | sdr | marketing | agency. Anything else (a blank
    # role included) is treated as least-privileged, never as an error.
    role: str = Field(default="sdr")
    is_active: bool = Field(default=True)
    # Off: never suggested for a new account (Backlog, Signals, Older accounts); what they own stays theirs (Rakesh, 5 Nov).
    takes_new_accounts: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def is_admin(self) -> bool:
        """Whether this account has workspace-administrator capabilities."""
        # The same admin-level roles as gtm.platform.identity.ADMIN_ROLES: the sales head and the CEO included.
        return self.role in {"admin", "sales_head", "ceo", "superadmin"}


class UserRead(SQLModel):
    id: UUID
    email: str
    name: str
    avatar_url: Optional[str] = None
    role: str
    is_active: bool
    takes_new_accounts: bool = True
    created_at: datetime
    updated_at: datetime


class UserUpdate(SQLModel):
    name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    takes_new_accounts: Optional[bool] = None
