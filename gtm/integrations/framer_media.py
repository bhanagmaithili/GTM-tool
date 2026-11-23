"""Framer's media library: upload ONE image and get its public https address back. Nothing else (no page, no CMS item, no draft, no publish, no deploy).

A separate class so the page client in framer.py stays reads-and-drafts only. It runs tools/framer/upload.mjs the same way framer.py runs its helper: key in the child's environment only,
never logged or returned. The CRM only calls it from a person's Create or Update draft click, through gtm/modules/content/image_push.py (which also refuses an unexpected answer).
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from gtm.integrations.brevo import ToolError
from gtm.integrations.framer import KEY_REFUSED, Framer

UPLOAD = Path(__file__).resolve().parents[2] / "tools" / "framer" / "upload.mjs"


class FramerMedia(Framer):
    async def upload_image(self, data: bytes, name: str, content_type: str) -> str:
        """The image's address in Framer's media library, as the helper reports it (image_push checks it is an https address)."""
        from gtm.integrations import framer as base  # lazy: the runner is looked up at call time

        request = {"op": "upload_image", "name": name, "content_type": content_type, "data": base64.b64encode(data).decode()}
        runner = self._runner if self._runner is not base._run_node else (lambda req, env: base._run_node(req, env, UPLOAD))
        answer: dict[str, Any] = await runner(request, {"FRAMER_API_KEY": self._key, "FRAMER_PROJECT_URL": self._project})
        if answer.get("ok") is True:
            return str((answer.get("result") or {}).get("url") or "")
        words = str(answer.get("error") or "").replace(self._key, "[key]") if self._key else str(answer.get("error") or "")
        raise ToolError(KEY_REFUSED if answer.get("access") else f"Framer couldn't take the image: {words[:200]}" if words.strip() else "Framer couldn't take the image.")
