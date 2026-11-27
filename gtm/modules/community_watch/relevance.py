"""Is a thread the scout found about a topic of the community it was found in? A thread is relevant when ALL the words of at least one of the community's topics (the watch list's "Topics to look for") are in its title or question, in any order, ignoring case,
small words and plural or -ing/-ed endings. A community with no topics, or a thread with no known community, is never judged (nothing to judge it against). Plain word matching: no model, no call, nothing sent."""
from __future__ import annotations

import re

_STOP = frozenset("a an the of to for in on and or with how what why when is are be your you our we it its at by from this that vs".split())
_SUFFIXES = ("ing", "ed", "es", "s")


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def words(text: str | None) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP}


def topic_lines(keywords: str | None) -> list[str]:
    """The topics as the watch list stores them: one per line, or separated by commas."""
    return [k.strip() for chunk in (keywords or "").splitlines() for k in chunk.split(",") if k.strip()]


def matching_topic(text: str | None, keywords: str | None) -> str | None:
    """The first topic whose words are all in the text, else None."""
    here = words(text)
    for topic in topic_lines(keywords):
        need = words(topic)
        if need and need <= here:
            return topic
    return None


def relevant(text: str | None, keywords: str | None) -> bool:
    """True when the community has no topics to judge by, else when some topic is in the text."""
    return not topic_lines(keywords) or matching_topic(text, keywords) is not None
