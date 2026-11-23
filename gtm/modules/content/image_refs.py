"""A piece's own images in its draft text (P1 images): ``![alt](crm-file:<file id>)``. Pure text helpers; nothing here reads the database or sends anything.

The CRM keeps the reference in the piece. Only the copy pushed to Framer or Brevo gets the platform's https address instead (image_push.py); text a person copies or a mail/LinkedIn draft
carries shows ``[image: name]`` and never the raw reference.
"""
from __future__ import annotations

import re
import uuid

REF = re.compile(r"!\[([^\]]*)\]\(crm-file:([0-9a-fA-F-]{36})\)")


def found(text: str | None) -> list[uuid.UUID]:
    """The file ids referenced, in order, each once (an id that is not a real uuid is ignored)."""
    out: list[uuid.UUID] = []
    for _, raw in REF.findall(text or ""):
        try:
            file_id = uuid.UUID(raw)
        except ValueError:
            continue
        if file_id not in out:
            out.append(file_id)
    return out


def swap(text: str, links: dict[uuid.UUID, str]) -> str:
    """Each reference becomes a standard image with the address given for it; a reference with no address stays as it is."""
    def one(m: re.Match[str]) -> str:
        try:
            url = links.get(uuid.UUID(m.group(2)))
        except ValueError:
            url = None
        return f"![{m.group(1)}]({url})" if url else m.group(0)

    return REF.sub(one, text or "")


def to_words(text: str, names: dict[uuid.UUID, str]) -> str:
    """Each reference becomes ``[image: name]`` (the file's name, else its alt text, else just 'image')."""
    def one(m: re.Match[str]) -> str:
        try:
            name = names.get(uuid.UUID(m.group(2)))
        except ValueError:
            name = None
        return f"[image: {name or m.group(1).strip() or 'image'}]"

    return REF.sub(one, text or "")
