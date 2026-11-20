"""A dry run never answers 500: a refusal from the tool, or anything unexpected, comes back as a plain 422 message the card shows."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.platform.errors import NotFound, Unprocessable

logger = logging.getLogger(__name__)
T = TypeVar("T")


async def never_500(session: AsyncSession, tool: str, work: Callable[[], Awaitable[T]]) -> T:
    try:
        return await work()
    except ToolError as error:
        await session.rollback()
        raise Unprocessable(str(error)) from error
    except (Unprocessable, NotFound):
        raise
    except Exception as error:  # noqa: BLE001 - a plain message for the person, the detail in the server log
        logger.exception("%s dry run failed", tool)
        await session.rollback()
        raise Unprocessable("The dry run stopped with an unexpected error. Ask an admin to check Settings > Integrations.") from error
