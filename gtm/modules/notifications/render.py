"""Turning a template and an event's details into a message (spec 10.5). What Studio and the web wrote is never trusted as markup."""
from __future__ import annotations

import html
import re

_TOKEN = re.compile(r"\{([a-z_]+)\}")
_LINK = re.compile(r"https?://[^\s<>\"']+")
BUTTON_LABEL = "Open in CRM"


def chat_safe(value: str) -> str:
    """Chat reads <users/all> as "everyone" and <url|text> as a disguised link, and these values come from outside."""
    return value.replace("<", "‹").replace(">", "›")


def unknown_tokens(template: str, known: tuple[str, ...]) -> list[str]:
    return [name for name in _TOKEN.findall(template) if name not in known]


def fill(template: str, tokens: dict[str, str]) -> str:
    """Fill the template. A line whose every token came up empty goes, so a message never says "Past context:" and stops."""
    lines = []
    for line in template.splitlines():
        found = _TOKEN.findall(line)
        if found and not any(tokens.get(name) for name in found):
            continue
        lines.append(_TOKEN.sub(lambda match: tokens.get(match.group(1)) or "", line))
    return "\n".join(lines).strip()


def subject_of(template: str, tokens: dict[str, str]) -> str:
    return " ".join(_TOKEN.sub(lambda match: tokens.get(match.group(1)) or "", template).split())


def _linked(line: str) -> str:
    """Escape everything, then make links of web addresses only."""
    parts, last = [], 0
    for match in _LINK.finditer(line):
        parts.append(html.escape(line[last : match.start()]))
        url = match.group(0)
        parts.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(url)}</a>')
        last = match.end()
    parts.append(html.escape(line[last:]))
    return "".join(parts)


def email_html(body: str, url: str | None, why: str | None) -> str:
    """The same sections, the CRM link as a button, and a line on why the reader got it."""
    paragraphs = "".join(f'<p style="margin:0 0 8px">{_linked(line)}</p>' for line in body.splitlines() if line.strip())
    button = (
        f'<p style="margin:16px 0"><a href="{html.escape(url, quote=True)}" style="background:#111;color:#fff;padding:8px 14px;border-radius:6px;text-decoration:none;display:inline-block">{BUTTON_LABEL}</a></p>'
        if url and url.startswith(("http://", "https://"))
        else ""
    )
    footer = f'<p style="margin:16px 0 0;color:#777;font-size:12px">{html.escape(why)}</p>' if why else ""
    return f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.45;color:#222">{paragraphs}{button}{footer}</div>'


def email_text(body: str, url: str | None, why: str | None) -> str:
    return "\n\n".join(part for part in (body, f"{BUTTON_LABEL}: {url}" if url else None, why) if part)
