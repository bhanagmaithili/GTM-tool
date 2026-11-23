"""Framer's side of a page: read the CMS collections, find one item by its CRM ID, and put an item there as a DRAFT. Nothing else.

This client has no way to publish or deploy: no publish call, no deploy call, no way to switch an item from draft to live. Every item it writes is a draft (the flag is set here,
never taken from the caller). A person makes it live in Framer. It reads and writes only through a small Node helper (framer-api is a Node package), run as a child process:
the request goes in on stdin as one JSON line, the answer comes back as one JSON line, and the key is handed over in the child's environment only, never in its arguments.
The key is never logged, returned or put in an error, and the helper's own error output is never shown.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from urllib.parse import urlparse
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

BRIDGE = Path(__file__).resolve().parents[2] / "tools" / "framer" / "bridge.mjs"
NOT_INSTALLED = "The Framer connection isn't installed on this build yet (it needs the Node helper). Nothing was contacted."
KEY_REFUSED = "Framer refused the key saved in Settings, Integrations."
# How long the CRM waits for the helper, per operation. Each is longer than the SUM of the helper's own limits for that operation
# (open the project 25 s, then 20 s per read step, 40 s to save), so the helper's own sentence always arrives first and the CRM never cuts a write short.
_TIMEOUTS = {"collections": 80, "find_item": 100, "upsert_draft": 210}
_TIMEOUT_DEFAULT = 80
SAVE_MAYBE = "Framer did not answer, so the draft may or may not have been saved. Check Framer before trying again (a retry matches the page by its CRM ID and will not make a second one)."
OPS = ("collections", "find_item", "upsert_draft")  # the only things the helper is ever asked
# The fields the "Pillar pages" collection has, by their exact Framer names (case-sensitive). A field the collection does not have is never written.
REQUIRED_FIELDS = ("Title", "Slug", "Body", "Meta title", "Meta description", "CRM ID", "Author", "Published date")
OPTIONAL_FIELDS = ("FAQ",)
TEST_SLUG = "test-do-not-publish"  # the Marketing team's own test item in the collection: the CRM never writes to it, matches it or reports it as a piece

Runner = Callable[[dict[str, Any], dict[str, str]], Awaitable[dict[str, Any]]]


def missing_fields(names: list[str], required: tuple[str, ...] = REQUIRED_FIELDS) -> list[str]:
    """Which required field names a collection lacks (exact match: Framer names are case-sensitive)."""
    return [name for name in required if name not in names]


async def _run_node(request: dict[str, Any], env: dict[str, str], script: Path | None = None) -> dict[str, Any]:
    node = os.environ.get("FRAMER_NODE") or shutil.which("node")  # the image sets FRAMER_NODE to its Node 22 (framer-api needs 22 or newer)
    script = script or BRIDGE
    if node is None or not script.is_file():
        raise ToolError(NOT_INSTALLED)
    child = await asyncio.create_subprocess_exec(
        node, str(script), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": os.environ.get("PATH", ""), **env},
    )  # fmt: skip
    async def _first_line() -> bytes:
        assert child.stdin is not None and child.stdout is not None
        child.stdin.write(json.dumps(request).encode())
        await child.stdin.drain()
        child.stdin.close()
        return await child.stdout.readline()  # the helper's one answer line; we do not wait for it to exit

    try:
        out = await asyncio.wait_for(_first_line(), timeout=_TIMEOUTS.get(str(request.get("op")), _TIMEOUT_DEFAULT))
    except TimeoutError:
        child.kill()  # our own child, by its handle
        await child.wait()
        raise ToolError(SAVE_MAYBE if request.get("op") == "upsert_draft" else "Framer did not answer: try again.") from None
    finally:
        if child.returncode is None:
            child.kill()  # our own child, by its handle; not waited for: the answer is already in hand
    try:
        answer = json.loads(out.decode().strip().splitlines()[0])
    except (ValueError, IndexError):
        raise ToolError("Framer gave an answer the CRM couldn't read.") from None
    return answer if isinstance(answer, dict) else {"ok": False, "error": "unreadable"}


class Framer:
    """Reads and drafts only (and reads the public page). There is deliberately nothing here that publishes or deploys."""

    def __init__(self, api_key: str, project_url: str, runner: Runner | None = None) -> None:
        self._key, self._project, self._runner = api_key, project_url, runner or _run_node

    @property
    def project_url(self) -> str:
        return self._project

    async def _ask(self, op: str, doing: str, **args: Any) -> Any:
        if op not in OPS:
            raise ToolError("That isn't something the CRM asks Framer.")
        answer = await self._runner({"op": op, **args}, {"FRAMER_API_KEY": self._key, "FRAMER_PROJECT_URL": self._project})
        if answer.get("ok") is True:
            return answer.get("result")
        if answer.get("access"):
            raise ToolError(KEY_REFUSED, access=True)
        words = str(answer.get("error") or "").replace(self._key, "[key]") if self._key else str(answer.get("error") or "")
        if answer.get("stalled"):
            raise ToolError(str(answer.get("error") or "Framer did not answer in time.")[:300])  # the helper names the stage that stalled
        if answer.get("ref") or answer.get("code"):  # Framer's own error: its words and the reference a person can send to Framer
            said = f"Framer said: {words[:200]}" if words.strip() else "Framer sent an error."
            raise ToolError(said + (f" (ref {str(answer['ref'])[:80]})" if answer.get("ref") else ""))
        raise ToolError(f"Framer couldn't {doing}" + (f": {words[:200]}" if words.strip() else "."))

    async def collections(self) -> list[dict[str, Any]]:
        """Every CMS collection: [{id, name, fields: [exact field names], field_info: [{name, type, required}]}]."""
        found = await self._ask("collections", "list the collections")
        return [
            {
                "id": str(c["id"]), "name": str(c["name"]), "fields": [str(f) for f in c.get("fields") or []],
                "field_info": [{"name": str(i.get("name")), "type": str(i.get("type") or "unknown"), "required": i.get("required") is True} for i in c.get("field_info") or [] if isinstance(i, dict)],
            }
            for c in found or []
        ]  # fmt: skip

    async def find_item(self, collection_id: str, crm_id: str) -> dict[str, Any] | None:
        """The item whose CRM ID field is this, as {id, draft, slug, title, fields}, or None."""
        found = await self._ask("find_item", "look for the item", collection=collection_id, crm_id=crm_id)
        return found if isinstance(found, dict) else None

    async def upsert_draft(self, collection_id: str, crm_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Make the item (or update the one with this CRM ID) as a DRAFT. Returns {id, draft: True}. `fields` is by exact field name; the draft flag is not the caller's to set."""
        if any(name.lower() == "draft" for name in fields):
            raise ToolError("An item is always put in Framer as a draft.")
        return await self._ask("upsert_draft", "put the item in the collection", collection=collection_id, crm_id=crm_id, fields=fields, draft=True)

    async def page_text(self, url: str, site_base_url: str) -> tuple[int, str] | None:
        """A plain read of the live page: (status, its text), or None when the site can't be reached. Only the site's own address (the base the admin saved) is ever read; nothing is sent."""
        wanted, base = urlparse(url), urlparse(site_base_url)
        if wanted.scheme not in ("http", "https") or not base.netloc or wanted.netloc.lower() != base.netloc.lower():
            raise ToolError("That isn't an address on the website the slot is set for.")
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.get(url, headers={"accept": "text/html"})
        except httpx.HTTPError:
            return None
        return response.status_code, response.text[:1_000_000]
