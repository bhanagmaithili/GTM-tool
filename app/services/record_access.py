"""Record ownership is independent of workspace-wide viewing access."""
from fastapi import HTTPException

# Admin-level roles: the same list as gtm.platform.identity.ADMIN_ROLES.
ADMIN_ROLES = frozenset({"admin", "sales_head", "ceo", "superadmin"})


def is_marketing_role(user) -> bool:
    return str(getattr(user, "role", "")).lower() in {"marketing", "marketing_head"}


def is_marketing_record(record) -> bool:
    """A Marketing Inbound lead: a marketing prospect/account, or an account shared into it."""
    return getattr(record, "lead_origin", None) == "marketing" or getattr(record, "marketing_shared_at", None) is not None


def has_marketing_authority(user, record) -> bool:
    """Admin-level rights for the marketing role, on Marketing Inbound records only."""
    return is_marketing_role(user) and is_marketing_record(record)


def can_edit_record(user, record) -> bool:
    if getattr(user, "is_admin", False) or str(getattr(user, "role", "")).lower() in ADMIN_ROLES:
        return True
    if has_marketing_authority(user, record):
        return True
    user_id = getattr(user, "id", None)
    return user_id is not None and user_id in (
        getattr(record, "assigned_to_id", None),
        getattr(record, "sdr_id", None),
        # A shared account's marketing owners can work it too (companies only).
        getattr(record, "marketing_ae_id", None),
        getattr(record, "marketing_sdr_id", None),
    )


def can_log_call(user) -> bool:
    """Calling is a team activity: any AE, SDR or admin may log a call on any prospect."""
    return getattr(user, "is_admin", False) or str(getattr(user, "role", "")).lower() in {
        *ADMIN_ROLES, "ae", "sdr",
    }


def authorize_company_edit(user, company) -> None:
    if not can_edit_record(user, company):
        raise HTTPException(403, "Only the assigned AE/SDR or an admin can edit this account.")


def authorize_prospect_delete(user, record=None, marketing_scope: bool = False) -> None:
    if is_marketing_role(user) and (marketing_scope or (record is not None and is_marketing_record(record))):
        # Marketing may delete Marketing Inbound prospects; bulk callers narrow the set.
        return
    if not (getattr(user, "is_admin", False) or str(getattr(user, "role", "")).lower() in {*ADMIN_ROLES, "ae", "sdr"}):
        raise HTTPException(403, "Only AEs, SDRs and admins can delete prospects.")


MARKETING_OWNER_FIELDS = frozenset({
    "marketing_ae_id", "marketing_ae_name", "marketing_ae_email",
    "marketing_sdr_id", "marketing_sdr_name", "marketing_sdr_email",
})
ACCOUNT_OWNER_FIELDS = frozenset({
    "assigned_to_id", "assigned_rep", "assigned_rep_email", "assigned_rep_name",
    "sdr_id", "sdr_email", "sdr_name", "sdr_assigned_at",
}) | MARKETING_OWNER_FIELDS


def may_assign_account(user, company=None, marketing_scope: bool = False) -> bool:
    """Admins set any account's owners. The marketing role sets Marketing Inbound's owners only: a marketing-only
    account's AE and SDR, and a shared account's MARKETING pair (``marketing_scope``: the request comes from Marketing
    Inbound, which writes that pair). It never sets a shared or regular account's own (sourcing) AE or SDR. With no
    company (a bulk request), ``marketing_scope`` lets it in and each account is checked again before it's written."""
    if getattr(user, "is_admin", False):
        return True
    if not is_marketing_role(user):
        return False
    if company is None:
        return marketing_scope
    return getattr(company, "lead_origin", None) == "marketing" or (marketing_scope and getattr(company, "marketing_shared_at", None) is not None)


def authorize_account_assignment(user, company=None, marketing_scope: bool = False) -> None:
    if not may_assign_account(user, company, marketing_scope):
        raise HTTPException(403, "Only admins can assign or unassign account owners.")


def authorize_account_owner_update(user, company, update_data) -> None:
    # Full edit forms may echo unchanged owner labels; only changes need assignment rights. Changing only the
    # marketing pair is Marketing Inbound's business; any other owner field is the account's sourcing pair.
    changed = {key for key in ACCOUNT_OWNER_FIELDS if key in update_data and update_data[key] != getattr(company, key, None)}
    if changed:
        authorize_account_assignment(user, company, marketing_scope=changed <= MARKETING_OWNER_FIELDS)
