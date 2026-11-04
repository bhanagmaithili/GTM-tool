"""
Gmail shared inbox client — polls for new emails via Gmail API.

Design:
  - Uses OAuth2 with offline refresh token (one-time browser consent).
  - Tracks last-processed historyId in Redis for efficient incremental sync.
  - Returns parsed EmailMessage dicts ready for matching → activity creation.

One-time setup:
  python -m app.clients.gmail_inbox
"""
from __future__ import annotations

import base64
import email.utils
import logging
import re
from urllib.parse import unquote
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from app.config import settings
from app.services.gmail_oauth import GMAIL_SCOPE, GOOGLE_TOKEN_URL

logger = logging.getLogger(__name__)

# Scopes: read-only access to the shared inbox
SCOPES = [GMAIL_SCOPE]

# A single messages.get can fail on a transient 429/5xx or a dropped socket.
# Retry it a couple of times before the caller has to treat the message as
# failed (and hold its cursor) — most of these clear within seconds.
FETCH_ATTEMPTS = 3
FETCH_BACKOFF_SECONDS = (1.0, 3.0)
# Gmail's after:/before: search is only second-precise and a just-received
# message can take a little while to become searchable, so a cursor set to
# "now" could step past mail that simply wasn't listed yet. Each window starts
# this far behind the cursor; the syncs' Message-ID dedupe absorbs repeats.
WINDOW_OVERLAP_SECONDS = 300


_GOOGLE_DOC = re.compile(r"https://docs\.google\.com/document/d/[\w-]+")


def _doc_link(payload: dict) -> str:
    """The first Google Doc linked in any part of the message, written out or percent-encoded inside a redirect."""
    data = (payload.get("body") or {}).get("data", "")
    if data and payload.get("mimeType", "").startswith("text/"):
        try:
            found = _GOOGLE_DOC.search(unquote(base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")))
        except ValueError:
            found = None
        if found:
            return found.group(0)
    for part in payload.get("parts") or []:
        if link := _doc_link(part):
            return link
    return ""


@dataclass
class EmailMessage:
    """Parsed email from the shared inbox."""
    message_id: str          # RFC Message-ID header (globally unique)
    gmail_id: str            # Gmail's internal message ID
    subject: str = ""
    from_addr: str = ""
    from_name: str = ""
    to_addrs: list[str] = field(default_factory=list)
    cc_addrs: list[str] = field(default_factory=list)
    bcc_addrs: list[str] = field(default_factory=list)
    body_text: str = ""      # Plain text body (truncated to 3000 chars)
    # The whole body, up to 40,000 characters: what a notetaker's notes need (gtm.modules.meetings.notetaker).
    full_text: str = ""
    # The Google Doc it links to. Gemini's plain text only says "Open meeting notes", and the address is in the HTML.
    doc_link: str = ""
    date: str = ""           # RFC 2822 date string
    thread_id: str = ""
    # When Gmail received it (epoch seconds) — the clock the after:/before:
    # search operators use, so it is what sync cursors must be built from.
    internal_date: int = 0
    # The Message-IDs this one answers (In-Reply-To, then References), so a
    # reply follows its thread onto the deal the earlier mail is filed on.
    in_reply_to: str = ""
    references: list[str] = field(default_factory=list)
    # Gmail's labels (DRAFT, SENT, CATEGORY_PROMOTIONS, …) and, when a header
    # says a machine sent it (a mailing list, a bulk send, an auto-reply), which.
    labels: list[str] = field(default_factory=list)
    bulk_reason: str = ""
    # Every header, lower-cased: an alias's mail is matched by To or Delivered-To, and a bounce by what it says (spec 49.5).
    headers: dict[str, str] = field(default_factory=dict)
    # The files attached to it, for the deal's Documents (spec 53.2). Bytes are fetched only for mail filed on a deal.
    attachments: list["Attachment"] = field(default_factory=list)


@dataclass
class Attachment:
    """One attached file: Gmail's attachment id to fetch it by, or its bytes when Gmail sent them inline in the message."""
    filename: str
    mime_type: str
    size: int
    attachment_id: str = ""
    data: bytes | None = None
    inline: bool = False   # Embedded in the body (a signature logo, a pasted image), not attached.
    part_id: str = ""      # Its place in the message, which stays the same; Gmail's attachment id doesn't.


def attachments_of(payload: dict) -> list[Attachment]:
    """Every part with a file name, depth first, as Gmail lists them."""
    found: list[Attachment] = []
    filename = (payload.get("filename") or "").strip()
    if filename:
        body = payload.get("body") or {}
        part_headers = {h["name"].lower(): h["value"] for h in payload.get("headers") or []}
        disposition = part_headers.get("content-disposition", "").strip().lower()
        inline = disposition.startswith("inline") or (bool(part_headers.get("content-id")) and not disposition.startswith("attachment"))
        raw = body.get("data")
        found.append(Attachment(
            filename=filename[:500], mime_type=(payload.get("mimeType") or "application/octet-stream")[:255], size=int(body.get("size") or 0),
            attachment_id=body.get("attachmentId") or "", data=base64.urlsafe_b64decode(raw) if raw and not body.get("attachmentId") else None, inline=inline,
            part_id=str(payload.get("partId") or "")[:32],
        ))  # fmt: skip
    for part in payload.get("parts") or []:
        found.extend(attachments_of(part))
    return found


# Headers bulk senders, mailing lists and auto-responders set (RFC 3834,
# RFC 2369/2919, and the de facto Precedence header).
BULK_PRECEDENCE = frozenset({"bulk", "list", "junk", "auto_reply"})


def bulk_reason(headers: dict[str, str]) -> str:
    """Why the headers say no person sent this, or "" when they don't."""
    auto = headers.get("auto-submitted", "").strip().lower()
    if auto and auto != "no":
        return f"auto-submitted: {auto}"[:60]
    precedence = headers.get("precedence", "").strip().lower()
    if precedence in BULK_PRECEDENCE:
        return f"precedence: {precedence}"
    if headers.get("list-unsubscribe") or headers.get("list-id"):
        return "mailing list"
    return ""


def _message_ids(header_value: str) -> list[str]:
    """The <message-id>s in an In-Reply-To or References header, in order."""
    return re.findall(r"<[^<>\s]+>", header_value or "")


class MessageFetchError(Exception):
    """A listed message could not be fetched/parsed even after retries."""

    def __init__(self, gmail_id: str, reason: str) -> None:
        super().__init__(f"{gmail_id}: {reason}")
        self.gmail_id = gmail_id
        self.reason = reason


@dataclass
class InboxWindow:
    """One bounded slice of a mailbox, as listed by ``list_window``."""

    after_epoch: int
    end_epoch: int
    message_ids: list[str]
    # True when even the narrowest window held more ids than we would list;
    # the oldest messages in it were not returned.
    overflow: bool = False


def _http_status(exc: Exception) -> Optional[int]:
    """Status code of a googleapiclient HttpError, without importing it."""
    resp = getattr(exc, "resp", None)
    status = getattr(resp, "status", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def plan_window(
    list_ids: Callable[[int, int, int], tuple[list[str], bool]],
    *,
    after_epoch: int,
    until_epoch: int,
    cap: int,
    min_span_seconds: int = 900,
) -> InboxWindow:
    """Pick the widest window [after_epoch, end) that holds at most ``cap`` ids.

    Gmail lists newest-first, so a window that holds more than we can process
    hides its OLDEST messages — advancing a cursor past such a window loses
    them for good (the old "more than N messages; older ones will be skipped"
    log line). Halving the window until it fits keeps every pass complete, so
    the caller can always advance its cursor to ``end_epoch``.

    ``list_ids(after, before, limit)`` returns ``(ids, truncated)``.
    """
    end = max(until_epoch, after_epoch + 1)
    while True:
        ids, truncated = list_ids(after_epoch, end, cap)
        if not truncated:
            return InboxWindow(after_epoch=after_epoch, end_epoch=end, message_ids=ids)
        span = end - after_epoch
        if span <= min_span_seconds:
            # Pathological burst: more than `cap` messages inside the minimum
            # span. Report it so the caller can decide; never loop forever.
            return InboxWindow(after_epoch=after_epoch, end_epoch=end, message_ids=ids, overflow=True)
        end = after_epoch + max(span // 2, min_span_seconds)


def _extract_addrs(header_value: str) -> list[str]:
    """Extract all email addresses from a To/Cc header value."""
    if not header_value:
        return []
    # email.utils.getaddresses handles "Name <addr>, Name2 <addr2>" etc.
    pairs = email.utils.getaddresses([header_value])
    return [addr.lower().strip() for _name, addr in pairs if addr]


def _serialize_credentials(creds) -> dict:
    return {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "scopes": list(creds.scopes or SCOPES),
        "expiry": creds.expiry.isoformat() if getattr(creds, "expiry", None) else None,
    }


def _get_credentials(token_payload: Optional[dict] = None):
    """Load or refresh OAuth2 credentials from token file."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = Path(settings.GMAIL_TOKEN_JSON)
    creds = None
    updated_token_payload = None

    if token_payload:
        info = {
            "token": token_payload.get("token"),
            "refresh_token": token_payload.get("refresh_token"),
            "scopes": token_payload.get("scopes") or SCOPES,
            "expiry": token_payload.get("expiry"),
            "client_id": settings.gmail_client_id,
            "client_secret": settings.gmail_client_secret,
            "token_uri": GOOGLE_TOKEN_URL,
        }
        creds = Credentials.from_authorized_user_info(info, SCOPES)
    elif token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        if token_payload is not None:
            updated_token_payload = _serialize_credentials(creds)
        else:
            token_path.write_text(creds.to_json())

    if not creds or not creds.valid:
        return None, updated_token_payload

    return creds, updated_token_payload


def _build_service(token_payload: Optional[dict] = None):
    """Build Gmail API service client."""
    from googleapiclient.discovery import build

    creds, updated_token_payload = _get_credentials(token_payload)
    if not creds:
        return None, updated_token_payload
    return build("gmail", "v1", credentials=creds, cache_discovery=False), updated_token_payload


class GmailInboxClient:
    """Polls a Gmail shared inbox for new messages."""

    def __init__(self, inbox: Optional[str] = None, token_payload: Optional[dict] = None) -> None:
        self.inbox = inbox or settings.GMAIL_SHARED_INBOX
        self.token_payload = token_payload
        self.updated_token_payload: Optional[dict] = None
        self.enabled = bool(self.inbox and (self.token_payload or settings.GMAIL_TOKEN_JSON))
        self._api = None

    def _service(self):
        """Build the API client once per sync run.

        Raises on a credential failure instead of returning nothing — callers
        must be able to tell "no new mail" apart from "fetch failed" so they
        don't advance their sync cursor past a window that was never read.
        """
        if self._api is None:
            service, updated_token_payload = _build_service(self.token_payload)
            if updated_token_payload:
                self.updated_token_payload = updated_token_payload
            if not service:
                raise RuntimeError("Gmail credentials not valid — run setup first")
            self._api = service
        return self._api

    def list_message_ids(
        self, *, after_epoch: int, before_epoch: Optional[int] = None, limit: int = 100
    ) -> tuple[list[str], bool]:
        """Ids of messages received in (after_epoch, before_epoch), newest first.

        Returns ``(ids, truncated)``; ``truncated`` means the window holds more
        than ``limit`` messages and the oldest ones were not listed.
        """
        if not self.enabled:
            return [], False
        query = f"after:{int(after_epoch)}"
        if before_epoch is not None:
            query += f" before:{int(before_epoch)}"
        ids: list[str] = []
        page_token: Optional[str] = None
        while len(ids) < limit:
            params: dict = {"userId": "me", "q": query, "maxResults": min(500, limit - len(ids))}
            if page_token:
                params["pageToken"] = page_token
            results = self._service().users().messages().list(**params).execute()
            ids.extend(ref["id"] for ref in results.get("messages", []) if ref.get("id"))
            page_token = results.get("nextPageToken")
            if not page_token:
                return ids, False
        return ids[:limit], True

    def list_window(
        self, *, after_epoch: int, until_epoch: int, cap: int, min_span_seconds: int = 900
    ) -> InboxWindow:
        """List the widest window starting at ``after_epoch`` that fits ``cap``."""
        return plan_window(
            lambda after, before, limit: self.list_message_ids(
                after_epoch=after, before_epoch=before, limit=limit
            ),
            after_epoch=after_epoch,
            until_epoch=until_epoch,
            cap=cap,
            min_span_seconds=min_span_seconds,
        )

    def fetch_message(self, gmail_id: str) -> Optional[EmailMessage]:
        """Fetch and parse one message, retrying transient failures.

        Returns None when Gmail says the message no longer exists (deleted
        between list and get — nothing to sync). Raises MessageFetchError when
        it still fails after FETCH_ATTEMPTS, so the caller can count it and
        hold its cursor instead of silently skipping it.
        """
        last_error = "unknown error"
        for attempt in range(FETCH_ATTEMPTS):
            try:
                raw = self._service().users().messages().get(
                    userId="me", id=gmail_id, format="full",
                ).execute()
            except Exception as exc:
                status = _http_status(exc)
                if status == 404:
                    logger.info("Gmail message %s no longer exists; skipping", gmail_id)
                    return None
                last_error = f"{type(exc).__name__}: {exc}"[:300]
                # 400 means the request itself is wrong; retrying won't help.
                if status == 400 or attempt == FETCH_ATTEMPTS - 1:
                    break
                time.sleep(FETCH_BACKOFF_SECONDS[min(attempt, len(FETCH_BACKOFF_SECONDS) - 1)])
                continue
            try:
                return self._parse_message(raw, gmail_id)
            except Exception as exc:
                # A malformed payload parses the same way every time.
                raise MessageFetchError(gmail_id, f"unparseable message: {exc}"[:300]) from exc
        raise MessageFetchError(gmail_id, last_error)

    def _parse_message(self, msg: dict, gmail_id: str) -> EmailMessage:
        headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}

        message_id = headers.get("message-id", gmail_id)
        subject = headers.get("subject", "(no subject)")
        from_raw = headers.get("from", "")
        to_raw = headers.get("to", "")
        cc_raw = headers.get("cc", "")
        bcc_raw = headers.get("bcc", "")
        date_raw = headers.get("date", "")

        # Parse sender
        from_pairs = email.utils.getaddresses([from_raw])
        from_name = from_pairs[0][0] if from_pairs else ""
        from_addr = from_pairs[0][1].lower() if from_pairs else ""

        # Extract body text
        body_text = self._extract_body(msg.get("payload", {}))

        try:
            internal_date = int(msg.get("internalDate") or 0) // 1000
        except (TypeError, ValueError):
            internal_date = 0
        in_reply_to = next(iter(_message_ids(headers.get("in-reply-to", ""))), "")

        return EmailMessage(
            message_id=message_id,
            gmail_id=gmail_id,
            subject=subject,
            from_addr=from_addr,
            from_name=from_name,
            to_addrs=_extract_addrs(to_raw),
            cc_addrs=_extract_addrs(cc_raw),
            bcc_addrs=_extract_addrs(bcc_raw),
            body_text=body_text[:3000],  # Truncate for cost efficiency
            full_text=body_text[:40000],
            doc_link=_doc_link(msg.get("payload", {})),
            date=date_raw,
            thread_id=msg.get("threadId", ""),
            internal_date=internal_date,
            in_reply_to=in_reply_to,
            references=_message_ids(headers.get("references", "")),
            labels=[str(label) for label in msg.get("labelIds") or []],
            bulk_reason=bulk_reason(headers),
            headers=headers,
            attachments=attachments_of(msg.get("payload", {})),
        )

    def fetch_attachment(self, gmail_id: str, attachment_id: str) -> bytes | None:
        """One attachment's bytes, or None when Gmail no longer has it."""
        try:
            raw = self._service().users().messages().attachments().get(userId="me", messageId=gmail_id, id=attachment_id).execute()
        except Exception as exc:
            if _http_status(exc) == 404:
                return None
            raise
        data = raw.get("data")
        return base64.urlsafe_b64decode(data) if data else None

    def find_gmail_id(self, message_id: str) -> str | None:
        """Gmail's own id for an RFC Message-ID in this mailbox, or None when it isn't there."""
        listed = self._service().users().messages().list(userId="me", q=f"rfc822msgid:{message_id.strip('<>')}", maxResults=1, includeSpamTrash=False).execute()
        found = listed.get("messages") or []
        return found[0]["id"] if found else None

    def _extract_body(self, payload: dict) -> str:
        """Recursively extract plain text body from Gmail message payload."""
        mime_type = payload.get("mimeType", "")

        # Direct text/plain part
        if mime_type == "text/plain" and "body" in payload:
            data = payload["body"].get("data", "")
            if data:
                return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

        # Multipart — recurse through parts, prefer text/plain
        parts = payload.get("parts", [])
        for part in parts:
            if part.get("mimeType") == "text/plain":
                data = part.get("body", {}).get("data", "")
                if data:
                    return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

        # Fallback: try text/html → strip tags
        for part in parts:
            if part.get("mimeType") == "text/html":
                data = part.get("body", {}).get("data", "")
                if data:
                    html = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
                    return re.sub(r"<[^>]+>", " ", html).strip()

        # Nested multipart
        for part in parts:
            nested = self._extract_body(part)
            if nested:
                return nested

        return ""


# ── One-time setup (run: python -m app.clients.gmail_inbox) ─────────────────

def _run_oauth_flow():
    """Interactive OAuth2 consent flow — run once to generate token.json."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds_path = Path(settings.GMAIL_CREDENTIALS_JSON)
    if not creds_path.exists():
        print(f"ERROR: Credentials file not found at {creds_path}")
        print("Download it from Google Cloud Console → APIs & Services → Credentials")
        return

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
    creds = flow.run_local_server(port=0)

    token_path = Path(settings.GMAIL_TOKEN_JSON)
    token_path.write_text(creds.to_json())
    print(f"Token saved to {token_path}")
    print("Gmail sync is now configured!")


if __name__ == "__main__":
    _run_oauth_flow()
