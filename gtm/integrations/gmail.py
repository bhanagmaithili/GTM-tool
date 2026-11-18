"""Google's side of outreach inboxes: the OAuth exchange, sending, and reading what comes back. Holds no state, and never logs a token."""
from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from gtm.platform.config import get_settings

SCOPES = (
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.settings.basic",
    "https://www.googleapis.com/auth/gmail.compose",  # a press or analyst pitch is made as a DRAFT in the author's own mailbox (B21-2); the CRM never sends it. Owner-approved 18 Nov.
)
# Errors that mean Google wants this inbox to slow down or stop, rather than that this one email is wrong.
_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded", "quotaExceeded", "abuse", "domainPolicy", "sendingLimitExceeded"})
_TIMEOUT = 30


class GmailError(Exception):
    """Gmail said no, or couldn't be reached. ``reconnect``: the grant is gone. ``limited``: it's a limit or abuse block. ``permanent``: this message will never go."""

    def __init__(self, message: str, *, status: int | None = None, reconnect: bool = False, limited: bool = False, permanent: bool = False) -> None:
        super().__init__(message)
        self.status, self.reconnect, self.limited, self.permanent = status, reconnect, limited, permanent


class HistoryTooOld(GmailError):
    """Gmail has forgotten the point we last read from."""


@dataclass
class Tokens:
    access_token: str
    expires_at: datetime
    refresh_token: str | None = None
    scopes: list[str] = field(default_factory=list)


@dataclass
class MailMessage:
    id: str
    thread_id: str | None
    labels: list[str]
    headers: dict[str, str]
    text: str

    def header(self, name: str) -> str:
        return self.headers.get(name.lower(), "")


class Gmail(Protocol):
    def connect_url(self, state: str) -> str: ...
    async def exchange_code(self, code: str, now: datetime) -> Tokens: ...
    async def refresh(self, refresh_token: str, now: datetime) -> Tokens: ...
    async def profile(self, access_token: str) -> dict[str, Any]: ...
    async def signature(self, access_token: str, email: str) -> str | None: ...
    async def send_as_list(self, access_token: str) -> list[dict[str, Any]]: ...
    async def send(self, access_token: str, raw: str, thread_id: str | None) -> dict[str, Any]: ...
    async def rfc_message_id(self, access_token: str, gmail_id: str) -> str | None: ...
    async def added_since(self, access_token: str, history_id: str) -> tuple[list[str], str | None]: ...
    async def recent_ids(self, access_token: str) -> list[str]: ...
    async def sent_to(self, access_token: str, address: str, subject: str) -> bool: ...
    async def message(self, access_token: str, gmail_id: str) -> MailMessage | None: ...


def text_of_signature(value: str | None) -> str | None:
    """Gmail keeps a signature as HTML. It's kept here as a person would type it."""
    if not value:
        return None
    text = re.sub(r"(?i)<br\s*/?>|</?div[^>]*>|</?p[^>]*>|</tr>", "\n", value)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = [line.strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() or None


_MARKDOWN_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
_ANY_LINK = re.compile(rf"{_MARKDOWN_LINK.pattern}|(https?://[^\s<>\"']+)")
_BULLET_LINE = re.compile(r"^[-*•]\s+(.*)$")
_NUMBER_LINE = re.compile(r"^(\d+)\.\s+(.*)$")


def plain_links(text: str) -> str:
    """An agent can write [label](url), which a plain text email would show as it stands. Gmail makes a bare address clickable."""
    return _BOLD.sub(r"\1", _MARKDOWN_LINK.sub(lambda found: found[2] if found[1].strip() == found[2] else f"{found[1]} ({found[2]})", text))


def _html_link(url: str, words: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{html.escape(words)}</a>'


def _html_links(line: str) -> str:
    parts, last = [], 0
    for found in _ANY_LINK.finditer(line):
        parts.append(html.escape(line[last : found.start()]))
        if found[2]:
            parts.append(_html_link(found[2], found[1]))
            last = found.end()
        else:
            # A full stop after an address is the sentence's, not the address's.
            url = found[3].rstrip(".,;:!?)")
            parts.append(_html_link(url, url))
            last = found.start() + len(url)
    parts.append(html.escape(line[last:]))
    return "".join(parts)


def _html_line(line: str) -> str:
    parts, last = [], 0
    for found in _BOLD.finditer(line):
        parts.append(_html_links(line[last : found.start()]))
        parts.append(f"<strong>{_html_links(found[1])}</strong>")
        last = found.end()
    parts.append(_html_links(line[last:]))
    return "".join(parts)


def with_signature(body: str, signature: str | None) -> str:
    """What goes out from a mailbox with a signature. Words that already end with it aren't signed twice."""
    words = (signature or "").strip()
    return body if not words or body.rstrip().endswith(words) else f"{body.rstrip()}\n\n{words}"


def has_formatting(text: str) -> bool:
    """Bold, a link on words or a list. A bare address isn't: every mail reader makes that a link."""
    return bool(_MARKDOWN_LINK.search(text) or _BOLD.search(text) or any(_BULLET_LINE.match(line) or _NUMBER_LINE.match(line) for line in text.splitlines()))


def _html_list(tag: str, items: list[str], start: str | None) -> str:
    opens = f'<{tag} start="{start}">' if start and start != "1" else f"<{tag}>"
    return opens + "".join(f"<li>{_html_line(item)}</li>" for item in items) + f"</{tag}>"


def linked_html(text: str) -> str:
    """The body as a person's email: their line breaks, a [label](url) as a link on its words, an address as a link, **words** in bold, "- " and "1. " as lists. Everything else is escaped, with no styling and no pixel."""
    blocks: list[str] = []
    words: list[str] = []
    items: list[str] = []
    tag, start = "", None

    def end_words() -> None:
        # A list makes its own space, so the blank lines around it don't add more.
        lines = "\n".join(words).strip("\n").split("\n") if blocks or words else []
        if any(line.strip() for line in lines):
            blocks.append("<br>\n".join(_html_line(line) for line in lines))
        words.clear()

    def end_list() -> None:
        nonlocal tag, start
        if items:
            blocks.append(_html_list(tag, list(items), start))
        items.clear()
        tag, start = "", None

    for line in text.splitlines():
        bullet, number = _BULLET_LINE.match(line), _NUMBER_LINE.match(line)
        if bullet or number:
            end_words()
            kind = "ul" if bullet else "ol"
            if tag and tag != kind:
                end_list()
            tag, start = kind, start or (number[1] if number else None)
            items.append(bullet[1] if bullet else number[2])
        else:
            end_list()
            words.append(line)
    end_words()
    end_list()
    return "<div>" + "\n".join(blocks) + "</div>"


def build_raw(*, from_email: str, from_name: str | None, to: str, subject: str, body: str, in_reply_to: str | None = None, references: str | None = None, cc: str | None = None, files: list[tuple[str, str, bytes]] | None = None) -> str:
    """As a person writes: no pixel, no rewritten links. Plain text alone, unless the body has formatting: then an HTML part too, so what the rep saw in the box is what arrives."""
    message = EmailMessage()
    message["To"] = to
    if cc:
        message["Cc"] = cc
    message["From"] = f"{from_name} <{from_email}>" if from_name else from_email
    message["Subject"] = subject
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = references or in_reply_to
    message.set_content(plain_links(body))
    if has_formatting(body):
        message.add_alternative(linked_html(body), subtype="html")
    for filename, content_type, data in files or []:  # (name, MIME type, bytes): real attachments
        maintype, _, subtype = (content_type or "application/octet-stream").partition("/")
        message.add_attachment(data, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=filename)
    return base64.urlsafe_b64encode(message.as_bytes()).decode().rstrip("=")


def _decode(data: str | None) -> str:
    if not data:
        return ""
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
    except ValueError:
        return ""


def _part_text(part: dict[str, Any], mime: str) -> str:
    if part.get("mimeType") == mime and (part.get("body") or {}).get("data"):
        return _decode(part["body"]["data"])
    for child in part.get("parts") or []:
        if found := _part_text(child, mime):
            return found
    return ""


def parse_message(raw: dict[str, Any]) -> MailMessage:
    payload = raw.get("payload") or {}
    headers = {str(item.get("name") or "").lower(): str(item.get("value") or "") for item in payload.get("headers") or []}
    text = _part_text(payload, "text/plain")
    if not text:
        text = html.unescape(re.sub(r"<[^>]+>", " ", _part_text(payload, "text/html")))
    return MailMessage(id=str(raw.get("id")), thread_id=raw.get("threadId"), labels=list(raw.get("labelIds") or []), headers=headers, text=text.strip())


def _problem(response: httpx.Response, doing: str) -> GmailError:
    reasons: set[str] = set()
    try:
        error = response.json().get("error") or {}
        reasons = {str(item.get("reason")) for item in error.get("errors") or [] if isinstance(item, dict)} if isinstance(error, dict) else set()
    except ValueError:
        pass
    status = response.status_code
    message = f"Gmail couldn't {doing} ({status})."
    if status == 401:
        return GmailError(message, status=status, reconnect=True)
    if status == 429 or reasons & _LIMIT_REASONS:
        return GmailError(f"Gmail says this inbox has hit a limit ({', '.join(sorted(reasons)) or status}).", status=status, limited=True)
    if status in (400, 404, 413):
        return GmailError(message, status=status, permanent=True)
    if status == 403:
        return GmailError(f"{message} It may be missing a permission.", status=status, reconnect=True)
    return GmailError(message, status=status)


class GmailClient:
    def __init__(self, *, client_id: str, client_secret: str, redirect_uri: str, oauth_base: str, api_base: str, token_url: str) -> None:
        self._client_id, self._client_secret, self._redirect_uri = client_id, client_secret, redirect_uri
        self._oauth_base, self._api_base, self._token_url = oauth_base.rstrip("/"), api_base.rstrip("/"), token_url

    def connect_url(self, state: str) -> str:
        # Always ask which account: a rep connects two, and Google would otherwise reuse whichever the browser's in.
        query = {"client_id": self._client_id, "redirect_uri": self._redirect_uri, "response_type": "code", "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "select_account consent", "state": state}
        return f"{self._oauth_base}/o/oauth2/v2/auth?{urlencode(query)}"

    async def _token(self, data: dict[str, str], now: datetime) -> Tokens:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(self._token_url, data={"client_id": self._client_id, "client_secret": self._client_secret, **data})
        except httpx.HTTPError as error:
            raise GmailError("Google couldn't be reached.") from error
        if response.status_code >= 400:
            code = ""
            try:
                code = str(response.json().get("error") or "")
            except ValueError:
                pass
            raise GmailError("Google needs this inbox connected again.", status=response.status_code, reconnect=code in ("invalid_grant", "unauthorized_client")) if code else GmailError("Google refused that.", status=response.status_code)
        body = response.json()
        return Tokens(access_token=body["access_token"], expires_at=now + timedelta(seconds=int(body.get("expires_in", 3600))), refresh_token=body.get("refresh_token"), scopes=str(body.get("scope") or "").split())

    async def exchange_code(self, code: str, now: datetime) -> Tokens:
        return await self._token({"code": code, "redirect_uri": self._redirect_uri, "grant_type": "authorization_code"}, now)

    async def refresh(self, refresh_token: str, now: datetime) -> Tokens:
        return await self._token({"refresh_token": refresh_token, "grant_type": "refresh_token"}, now)

    async def _call(self, method: str, path: str, access_token: str, doing: str, **kwargs: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                return await client.request(method, f"{self._api_base}/gmail/v1/users/me{path}", headers={"Authorization": f"Bearer {access_token}"}, **kwargs)
        except httpx.HTTPError as error:
            raise GmailError(f"Gmail couldn't {doing}: it couldn't be reached.") from error

    async def profile(self, access_token: str) -> dict[str, Any]:
        response = await self._call("GET", "/profile", access_token, "read the inbox")
        if response.status_code >= 400:
            raise _problem(response, "read the inbox")
        return response.json()

    async def signature(self, access_token: str, email: str) -> str | None:
        response = await self._call("GET", "/settings/sendAs", access_token, "read the signature")
        if response.status_code >= 400:
            raise _problem(response, "read the signature")
        aliases = response.json().get("sendAs") or []
        chosen = next((item for item in aliases if str(item.get("sendAsEmail") or "").lower() == email.lower()), None) or next((item for item in aliases if item.get("isPrimary")), None)
        return text_of_signature((chosen or {}).get("signature"))

    async def send_as_list(self, access_token: str) -> list[dict[str, Any]]:
        """Every From this mailbox may use (users.settings.sendAs.list), its own address among them."""
        response = await self._call("GET", "/settings/sendAs", access_token, "read its aliases")
        if response.status_code >= 400:
            raise _problem(response, "read its aliases")
        return list(response.json().get("sendAs") or [])

    async def send(self, access_token: str, raw: str, thread_id: str | None) -> dict[str, Any]:
        response = await self._call("POST", "/messages/send", access_token, "send it", json={"raw": raw, **({"threadId": thread_id} if thread_id else {})})
        if response.status_code >= 400:
            raise _problem(response, "send it")
        return response.json()

    async def rfc_message_id(self, access_token: str, gmail_id: str) -> str | None:
        """What the next email in this thread answers. Best effort: the email's already gone by now."""
        try:
            response = await self._call("GET", f"/messages/{gmail_id}", access_token, "read it", params={"format": "metadata", "metadataHeaders": "Message-ID"})
        except GmailError:
            return None
        if response.status_code >= 400:
            return None
        headers = (response.json().get("payload") or {}).get("headers") or []
        return next((str(item.get("value") or "").strip() or None for item in headers if str(item.get("name") or "").lower() == "message-id"), None)

    async def added_since(self, access_token: str, history_id: str) -> tuple[list[str], str | None]:
        found: list[str] = []
        latest: str | None = None
        token: str | None = None
        while True:
            params = {"startHistoryId": history_id, "historyTypes": "messageAdded", **({"pageToken": token} if token else {})}
            response = await self._call("GET", "/history", access_token, "read new mail", params=params)
            if response.status_code == 404:
                raise HistoryTooOld("Gmail no longer has that point in its history.", status=404)
            if response.status_code >= 400:
                raise _problem(response, "read new mail")
            body = response.json()
            latest = body.get("historyId") or latest
            for item in body.get("history") or []:
                found.extend(str(added["message"]["id"]) for added in item.get("messagesAdded") or [] if (added.get("message") or {}).get("id"))
            token = body.get("nextPageToken")
            if not token:
                return list(dict.fromkeys(found)), latest

    async def recent_ids(self, access_token: str) -> list[str]:
        response = await self._call("GET", "/messages", access_token, "read new mail", params={"q": "newer_than:2d", "maxResults": 200})
        if response.status_code >= 400:
            raise _problem(response, "read new mail")
        return [str(item["id"]) for item in response.json().get("messages") or [] if item.get("id")]

    async def sent_to(self, access_token: str, address: str, subject: str) -> bool:
        """Whether this inbox has lately sent this person an email with this subject."""
        words = subject.replace('"', " ").strip()
        query = f'in:sent to:{address} newer_than:7d' + (f' subject:"{words}"' if words else "")
        response = await self._call("GET", "/messages", access_token, "check what's been sent", params={"q": query, "maxResults": 1})
        if response.status_code >= 400:
            raise _problem(response, "check what's been sent")
        return bool(response.json().get("messages"))

    async def message(self, access_token: str, gmail_id: str) -> MailMessage | None:
        response = await self._call("GET", f"/messages/{gmail_id}", access_token, "read it", params={"format": "full"})
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise _problem(response, "read it")
        return parse_message(response.json())


def gmail_client() -> GmailClient:
    settings = get_settings()
    return GmailClient(
        client_id=settings.gmail_client_id or settings.google_client_id, client_secret=settings.gmail_client_secret or settings.google_client_secret, redirect_uri=settings.outreach_oauth_redirect_uri,
        oauth_base=settings.google_oauth_base, api_base=settings.gmail_api_base, token_url=settings.google_token_url,
    )  # fmt: skip
