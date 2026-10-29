"""The sources a research run saw, and the ones its brief cites.

Web sources are what Claude's searches returned and the pages it read; a brief may cite only those, by URL.
CRM and knowledge sources are the records we handed it, cited by their key ("crm:call:<id>", "knowledge:<id>").
Anything else a brief cites is dropped: a source the run never saw can't back a claim.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

Kind = Literal["web", "crm", "knowledge"]
_TRACKING = ("utm_", "gclid", "fbclid", "mc_", "ref_src", "_hs")


def normalize(url: str) -> str:
    """One spelling per page: https, lower-case host without www, no fragment, tracking parameters or trailing slash."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith(_TRACKING)])
    host = parts.netloc.lower().removeprefix("www.")
    return urlunsplit(("https", host, parts.path.rstrip("/") or "", query, ""))


def domain(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


@dataclass
class Source:
    key: str  # the URL for a web page, else "crm:<type>:<id>" or "knowledge:<id>"
    kind: Kind
    title: str
    url: str | None = None
    published: str | None = None  # as the search reported it ("3 weeks ago", "2026-10-01")
    ref: dict[str, str] = field(default_factory=dict)  # a CRM record: {"type": "call", "id": ...}

    def dump(self, number: int) -> dict[str, Any]:
        return {"n": number, "key": self.key, "kind": self.kind, "title": self.title, "url": self.url,
                "domain": domain(self.url) if self.url else None, "published": self.published, "ref": self.ref or None}  # fmt: skip


class Registry:
    """Every source one run saw, in the order it saw them; ``cite`` numbers the ones a brief uses."""

    def __init__(self) -> None:
        self._seen: dict[str, Source] = {}
        self._cited: list[str] = []

    def __len__(self) -> int:
        return len(self._seen)

    def add(self, source: Source) -> None:
        key = normalize(source.key) if source.kind == "web" else source.key
        if key not in self._seen:
            self._seen[key] = Source(key, source.kind, source.title.strip() or (domain(source.url) if source.url else key), source.url,
                                     source.published, source.ref)  # fmt: skip

    def add_web(self, url: str | None, title: str | None, published: str | None = None) -> None:
        if url and url.startswith(("http://", "https://")):
            self.add(Source(url, "web", title or "", url, published))

    def collect(self, blocks: list[Any]) -> int:
        """The pages in a response's search results, fetched pages and citations; returns the searches it ran."""
        searches = 0
        for block in blocks:
            kind = getattr(block, "type", None)
            if kind == "server_tool_use" and getattr(block, "name", None) == "web_search":
                searches += 1
            elif kind == "web_search_tool_result" and isinstance(block.content, list):
                for result in block.content:
                    self.add_web(getattr(result, "url", None), getattr(result, "title", None), getattr(result, "page_age", None))
            elif kind == "web_fetch_tool_result":
                result = block.content
                document = getattr(result, "content", None)
                self.add_web(getattr(result, "url", None), getattr(document, "title", None), getattr(result, "retrieved_at", None))
            elif kind == "text":
                for citation in getattr(block, "citations", None) or []:
                    self.add_web(getattr(citation, "url", None), getattr(citation, "title", None))
        return searches

    def cite(self, keys: list[str]) -> list[int]:
        """The numbers of the sources these keys name; keys for anything this run never saw are dropped."""
        numbers: list[int] = []
        for raw in keys:
            key = raw.strip()
            found = self._seen.get(key) or self._seen.get(normalize(key))
            if found is None:
                continue
            if found.key not in self._cited:
                self._cited.append(found.key)
            number = self._cited.index(found.key) + 1
            if number not in numbers:
                numbers.append(number)
        return numbers

    def cited(self) -> list[dict[str, Any]]:
        return [self._seen[key].dump(index + 1) for index, key in enumerate(self._cited)]

    def listing(self, kinds: tuple[Kind, ...] = ("crm", "knowledge")) -> str:
        """The records we handed the model, one per line with its key, for its prompt."""
        return "\n".join(f"- [{s.key}] {s.title}" for s in self._seen.values() if s.kind in kinds)
