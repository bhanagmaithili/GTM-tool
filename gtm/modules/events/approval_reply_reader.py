"""Reading the recent mail of the mailbox approval emails are sent from, through the CRM's existing Gmail client (``gtm.integrations.gmail``).

Approval emails go out through the Notifications module from its sender mailbox: the Notifications ``sender_mailbox`` setting, or, with none set, the
Report Sender (Settings, Report sender). A reply lands in that mailbox. The outreach inbox sync reads only outreach inboxes, not this one, so this
is a second, read only reader over the same Gmail calls (``recent_ids`` then ``message``): no history cursor of its own, because capture is idempotent
per message id and only looks at the last two days of mail that carries a token.

It needs a Google grant with the ``gmail.readonly`` scope on that mailbox. The Report Sender is connected for sending (``gmail.send``) only, so until an
admin reconnects it with read access the reader raises ``NeedsReadAccess`` and nothing is read. A token is handed over by ``access_token`` and never logged.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from gtm.integrations.gmail import Gmail, MailMessage
from gtm.modules.events.approval_reply_text import TOKEN

READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
MAX_MESSAGES = 100
NEEDS_READ_ACCESS = "The mailbox approval emails are sent from hasn't allowed the CRM to read mail yet (Gmail read access)."


class NeedsReadAccess(Exception):
    """The sender mailbox isn't connected with the read scope: the tick reports it and reads nothing."""


class GmailReplyReader:
    def __init__(self, gmail: Gmail, access_token: Callable[[], Awaitable[str]]) -> None:
        self._gmail, self._access_token = gmail, access_token

    async def recent(self) -> list[MailMessage]:
        token = await self._access_token()
        found: list[MailMessage] = []
        for gmail_id in (await self._gmail.recent_ids(token))[:MAX_MESSAGES]:
            message = await self._gmail.message(token, gmail_id)
            # Only mail that carries the exact token is worth keeping in memory; everything else is dropped unread by the rest of the code.
            if message is not None and TOKEN.search(f"{message.header('subject')}\n{message.text}"):
                found.append(message)
        return found
