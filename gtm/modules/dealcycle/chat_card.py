"""The meeting highlights as a chat post and an email (spec 33.2). The agent writes plain lines, worded differently each time, so this only gives them shape.

The meeting on its own line under a bold title, everyone joining as a bullet with their LinkedIn behind a link, a bold label on each
section, signals as bullets, and a blank line between sections. The words stay the agent's, and they're made safe here because the
result carries markup: what the agent wrote can't ping anyone, disguise a link or add markup of its own.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

from gtm.modules.notifications.render import chat_safe, linked

_SEPARATOR = " | "
_WEB = re.compile(r"^https?://[^\s<>|]+$")
_LABELLED = re.compile(r"^([A-Z][^:|]{0,38}):\s+(.+)$")
_WHEN = re.compile(r"\d")
_BULLET = re.compile(r"^[-–•*]\s+")
_JOINING = "Who's joining"
_SECTION = 'style="margin:0 0 12px"'
_LIST_TITLE = 'style="margin:0 0 4px"'
_LIST = 'style="margin:0 0 12px;padding-left:20px"'
_ITEM = 'style="margin:0 0 4px"'


@dataclass(frozen=True)
class _Title:
    title: str
    when: str | None = None


@dataclass(frozen=True)
class _Person:
    who: str
    link: str
    why: str | None


@dataclass(frozen=True)
class _Joining:
    people: tuple[_Person, ...]


@dataclass(frozen=True)
class _Points:
    label: str
    points: tuple[str, ...]


@dataclass(frozen=True)
class _Said:
    label: str | None
    said: str


def _clean(text: str) -> str:
    return text.replace("**", "").strip()


def _heading(line: str) -> _Title:
    title, _, when = line.rpartition(_SEPARATOR)
    return _Title(_clean(title), _clean(when)) if _WHEN.search(when) else _Title(_clean(line))


def _person(line: str) -> _Person | None:
    """ "Name, title | LinkedIn | why they matter", which is how the agent lists who's coming."""
    parts = [part.strip() for part in line.split(_SEPARATOR)]
    link = next((part for part in parts if _WEB.match(part)), None)
    if link is None:
        return None
    rest = [part for part in parts if part != link and part]
    if not rest:
        return None
    who, *why = rest
    return _Person(_clean(who), link, _clean(" ".join(why)) if why else None)


def _section(line: str) -> _Points | _Said:
    found = _LABELLED.match(line)
    if found is None:
        return _Said(None, _clean(line))
    label, said = _clean(found.group(1)), found.group(2)
    points = [point for point in said.split("; ") if point.strip()]
    if "signal" in label.lower() and len(points) > 1:
        return _Points(label, tuple(_clean(point) for point in points))
    return _Said(label, _clean(said))


def _bare(line: str) -> str:
    """Without the agent's own bullet or bold, which would hide what the line is."""
    return _BULLET.sub("", _clean(line))


def _blocks(highlights: str) -> list[_Title | _Joining | _Points | _Said]:
    lines = [line for line in map(_bare, highlights.splitlines()) if line]
    blocks: list[_Title | _Joining | _Points | _Said] = []
    joining: list[_Person] = []

    def close_joining() -> None:
        if joining:
            blocks.append(_Joining(tuple(joining)))
            joining.clear()

    for index, line in enumerate(lines):
        if index == 0 and _SEPARATOR in line:
            blocks.append(_heading(line))
            continue
        person = _person(line) if _SEPARATOR in line else None
        if person:
            joining.append(person)
            continue
        close_joining()
        blocks.append(_section(line))
    close_joining()
    return blocks


def _link_name(link: str) -> str:
    return "LinkedIn" if "linkedin." in link.lower() else "Link"


def _chat_person(person: _Person) -> str:
    return f"• *{chat_safe(person.who)}* (<{person.link}|{_link_name(person.link)}>)" + (f": {chat_safe(person.why)}" if person.why else "")


def _chat_block(block: _Title | _Joining | _Points | _Said) -> str:
    if isinstance(block, _Title):
        return "\n".join([f"*{chat_safe(block.title)}*", *([chat_safe(block.when)] if block.when else [])])
    if isinstance(block, _Joining):
        return "\n".join([f"*{_JOINING}*", *map(_chat_person, block.people)])
    if isinstance(block, _Points):
        return "\n".join([f"*{chat_safe(block.label)}*", *(f"• {chat_safe(point)}" for point in block.points)])
    return f"*{chat_safe(block.label)}:* {chat_safe(block.said)}" if block.label else chat_safe(block.said)


def for_chat(highlights: str) -> str:
    return "\n\n".join(map(_chat_block, _blocks(highlights)))


def _email_person(person: _Person) -> str:
    named = f'<a href="{html.escape(person.link, quote=True)}">{_link_name(person.link)}</a>'
    return f"<li {_ITEM}><strong>{html.escape(person.who)}</strong> ({named})" + (f": {linked(person.why)}" if person.why else "") + "</li>"


def _email_list(title: str, items: list[str]) -> str:
    return f"<p {_LIST_TITLE}><strong>{html.escape(title)}</strong></p><ul {_LIST}>{''.join(items)}</ul>"


def _email_block(block: _Title | _Joining | _Points | _Said) -> str:
    if isinstance(block, _Title):
        when = f'<p style="margin:0;color:#555">{linked(block.when)}</p>' if block.when else ""
        return f'<div style="margin:0 0 16px"><p style="margin:0;font-size:16px"><strong>{html.escape(block.title)}</strong></p>{when}</div>'
    if isinstance(block, _Joining):
        return _email_list(_JOINING, [_email_person(person) for person in block.people])
    if isinstance(block, _Points):
        return _email_list(block.label, [f"<li {_ITEM}>{linked(point)}</li>" for point in block.points])
    return f"<p {_SECTION}><strong>{html.escape(block.label)}:</strong> {linked(block.said)}</p>" if block.label else f"<p {_SECTION}>{linked(block.said)}</p>"


def for_email(highlights: str) -> str:
    """The same card as HTML, for the email. Everything the agent wrote is escaped, and only a web address becomes a link."""
    return "".join(map(_email_block, _blocks(highlights)))
