"""What a person sees of a packager's package on the Publish step: the message text, its captions, the tracked link and the how-to-share steps (the internal chat packager's keys). Display only: nothing here posts, sends or changes the package.

Only a package a packager really made is shown. The in-CRM stub's note and a raw Studio envelope (a ``succeeded`` answer that carried no ``result.package``) are not packages and show nothing; the piece then reads as not packaged.
"""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import pipeline

SHOWN = ("message_text", "captions", "link", "how_to_share")


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _link(value: Any) -> str | None:
    return _text(value.get("url") if isinstance(value, dict) else value)


def view(package: Any) -> dict[str, Any] | None:
    """{message_text, captions[{label, text}], link, how_to_share[]} from Run.package, or None when it holds none of them."""
    if not isinstance(package, dict) or package.get("stub") or pipeline.is_envelope(package):
        return None
    captions = [{"label": _text(c.get("label")) or "", "text": text} for c in package.get("captions") or [] if isinstance(c, dict) and (text := _text(c.get("text")))]
    steps = [s for s in (_text(h) for h in package.get("how_to_share") or []) if s]
    out = {"message_text": _text(package.get("message_text")), "captions": captions, "link": _link(package.get("link")), "how_to_share": steps}
    return out if any(out.values()) else None
