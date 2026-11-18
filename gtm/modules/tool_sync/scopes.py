"""'Can it do what the next step needs?' from the permissions a token was granted (X1-a). Reads nothing: the sign-in answer already named them."""

from __future__ import annotations


def can_do(granted: list[str], needs: str, doing: str, where: str) -> tuple[bool | None, str]:
    """(True/False/None, plain sentence). None when the sign-in did not list any permissions, so nothing can be said either way."""
    if not granted:
        return None, f"Can {doing}: not known. {where} did not say which permissions this token has."
    if needs in granted:
        return True, f"Can {doing}: yes."
    return False, f"Can {doing}: no. This token lacks {needs}, so a first {doing} would be refused. Create a new token with it."
