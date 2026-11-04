"""Dialing through Aircall's API (spec 54.3, Rakesh 4 Nov): Aircall rings the rep's own Aircall app, then dials the prospect from the
rep's own Aircall number. The rep's app must be signed in and available, so that's checked first; anything that stops the dial
sends the call by Phone, with the reason on screen.
"""
from __future__ import annotations

import logging
from typing import Any

from app.clients.aircall import AircallClient, AircallError
from gtm.modules.calling.models import CallingRepRecord
from gtm.modules.calling.schemas import AircallCheck, AircallNumber, AircallPerson
from gtm.modules.calling.settings import Credentials

logger = logging.getLogger(__name__)


def client(found: Credentials) -> Any:
    """Tests swap this for a fake: no test ever reaches Aircall."""
    return AircallClient(api_id=found.api_id, api_token=found.api_token)


async def check(found: Credentials | None) -> AircallCheck:
    """The test button, and what the rep mapping picks from: Aircall's users and numbers."""
    if found is None:
        return AircallCheck(ok=False, detail="Aircall isn't connected.")
    aircall = client(found)
    try:
        users = await aircall.list_users()
        numbers = await aircall.list_numbers()
        available = {item.get("id"): item.get("availability") for item in await aircall.list_user_availabilities()}
    except AircallError as error:
        return AircallCheck(ok=False, detail="Aircall turned the credentials down." if error.status_code in (401, 403) else f"Aircall didn't answer as expected ({error.status_code}).")
    except Exception:  # noqa: BLE001 - a network problem reads as "not reachable", never as a crash on the settings page
        logger.exception("Aircall check failed")
        return AircallCheck(ok=False, detail="Aircall couldn't be reached.")
    return AircallCheck(
        ok=True, detail=f"Connected: {len(users)} users and {len(numbers)} numbers.",
        users=[AircallPerson(id=int(user["id"]), name=user.get("name"), email=user.get("email"), available=available.get(user.get("id")) == "available" if user.get("id") in available else None) for user in users if user.get("id") is not None],
        numbers=[AircallNumber(id=int(number["id"]), name=number.get("name"), digits=str(number.get("digits") or "")) for number in numbers if number.get("id") is not None],
    )  # fmt: skip


async def why_not(found: Credentials | None, rep: CallingRepRecord | None) -> str | None:
    """None when Aircall can dial for this rep, else why not, in words for them. Doesn't call Aircall."""
    if found is None:
        return "Aircall isn't connected"
    if rep is None or not rep.aircall_user_id:
        return "You're not set up in Aircall yet"
    if not rep.aircall_number_id:
        return "You have no Aircall number to call from yet"
    return None


async def dial(found: Credentials, rep: CallingRepRecord, phone: str) -> str | None:
    """Starts the call. None when Aircall is ringing the rep's app, else why it couldn't, for the fallback message."""
    aircall = client(found)
    try:
        availability = {item.get("id"): item.get("availability") for item in await aircall.list_user_availabilities()}
        if availability.get(rep.aircall_user_id) not in (None, "available"):
            return "Your Aircall app isn't available (signed out or busy)"
        if not await aircall.initiate_call(rep.aircall_user_id, rep.aircall_number_id, phone):
            return "Aircall couldn't start the call"
    except AircallError:
        return "Aircall couldn't start the call"
    except Exception:  # noqa: BLE001 - whatever goes wrong, the rep can still call by Phone
        logger.exception("Aircall dial failed")
        return "Aircall couldn't be reached"
    return None
