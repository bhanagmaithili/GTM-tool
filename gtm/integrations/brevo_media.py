"""Brevo's image gallery: fetch ONE image from a public https address into the gallery and get its gallery address back (POST /emailCampaigns/images). Nothing else: no campaign, no list, no send.

A separate class so the campaign client in brevo_campaigns.py stays drafts-tests-reads only. The key is never logged, returned or put in an error. The CRM only calls this from a person's
Create or Update draft click, through gtm/modules/content/image_push.py (which also refuses an unexpected answer).
"""
from __future__ import annotations

from gtm.integrations.brevo_campaigns import BrevoCampaigns


class BrevoMedia(BrevoCampaigns):
    async def upload_image(self, public_url: str, name: str) -> str:
        """The image's public address in the gallery, as Brevo reports it ({url}); '' when the answer has none. Brevo takes ONLY an absolute public https address to fetch (a data: address or base64 is refused with 400), so the picture is hosted first (Framer) and that address is given here."""
        response = await self._call("POST", "/emailCampaigns/images", "upload the image", json={"imageUrl": public_url, "name": name})
        if response.status_code >= 400:
            raise self._refusal(response, "upload the image")
        try:
            body = response.json()
        except ValueError:
            return ""
        return str(body.get("url") or "") if isinstance(body, dict) else ""
