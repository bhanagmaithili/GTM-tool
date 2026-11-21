"""An unfilled link placeholder the agent left in its words ("{UTM_LINK}"): taken out, with the space before it, of any text that goes to a tool draft. Pure and import-free, so Framer and Brevo can both use it.

Only the text being built for the draft changes; the piece's stored body is never touched."""
from __future__ import annotations

import re

_UTM_TOKEN = re.compile(r"[ \t]*\{UTM_[A-Z_]*\}")  # "Read more {UTM_LINK}." -> "Read more."


def strip_link_placeholders(text: str) -> str:
    """The same words without any unfilled {UTM_...} placeholder and the spaces before it; text with none comes back exactly as it is."""
    return _UTM_TOKEN.sub("", text) if "{UTM_" in text else text
