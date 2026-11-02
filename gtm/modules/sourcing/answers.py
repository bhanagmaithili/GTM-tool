"""Where in what Studio posts back the answer is (spec 29.2): a workflow's output, or the agent's words in a runAgent callback."""
from __future__ import annotations

from typing import Any

# Where a runAgent callback may hold the agent's answer. Studio sends agent_response. The raw payload's kept too.
_AGENT_ANSWER = "agent_response"
_ANSWER_KEYS = ("output", _AGENT_ANSWER, "result", "response", "answer", "message", "content", "text")


def _agents_words(value: Any) -> Any:
    """An agent's answer is its text, or an object or content blocks holding the text. Studio's is {files, result, sessionId}. Anything else is the answer itself."""
    if isinstance(value, list):
        texts = [item["text"] for item in value if isinstance(item, dict) and isinstance(item.get("text"), str)]
        return "\n".join(texts) if texts else value
    if isinstance(value, dict):
        for key in ("result", "output", "response", "answer", "message", "content", "text"):
            if isinstance(value.get(key), (str, list, dict)) and value[key]:
                return _agents_words(value[key])
    return value


def answer_in(body: dict[str, Any]) -> Any:
    for place in (body, body.get("data") if isinstance(body.get("data"), dict) else {}):
        for key in _ANSWER_KEYS:
            if place.get(key) not in (None, ""):
                return _agents_words(place[key]) if key == _AGENT_ANSWER else place[key]
    return None
