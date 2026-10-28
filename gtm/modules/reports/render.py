"""One email kit for every rebuilt report: a header, tiles, tables, sections, links, the
what-changed note and a footer that says how the numbers are counted.

Mail clients drop stylesheets, so the HTML carries inline styles on tables; every email has a
plain-text twin built from the same parts.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
INK, MUTED, FAINT, LINE, HEAD, LINK = "#1f2328", "#5f6b7a", "#98a2b3", "#e4e7ec", "#f7f8fa", "#2f54c9"
NOTE_BG, NOTE_LINE = "#f3f6fd", "#c9d6f5"
# (background, text, word): the word goes with the colour so the state never rests on colour alone.
RAG = {"green": ("#e6f4ea", "#1e6b34", "on track"), "amber": ("#fff4dc", "#8a5a00", "close"), "red": ("#fdeceb", "#a8261c", "behind")}
PILLS = {"mql": ("#fff1e6", "#b54708"), "event": ("#f1edfd", "#5b3fc4"), "muted": ("#f1f2f4", "#5f6b7a")}


@dataclass
class Cell:
    text: str
    href: str | None = None
    rag: str | None = None
    note: str | None = None  # a smaller grey line under the text
    pills: list[tuple[str, str]] = field(default_factory=list)  # (text, PILLS key)
    muted: bool = False


Value = Cell | str | int | float | None


@dataclass
class Table:
    headers: list[str]
    rows: list[list[Value]]
    numeric: frozenset[int] = frozenset()  # right-aligned columns
    total: list[Value] | None = None
    empty: str = "Nothing in this period."


@dataclass
class Section:
    title: str
    parts: list[Table | str]  # a string is a paragraph; a list item when it starts with "• "
    count: int | None = None


@dataclass
class Document:
    title: str
    subtitle: str
    tiles: list[tuple[str, str, str | None]]  # (label, value, hint)
    sections: list[Section]
    how_we_count: list[str]
    what_changed: list[str] | None = None
    footer: str = ""
    app_url: str | None = None


@dataclass(frozen=True)
class Email:
    subject: str
    text: str
    html: str


def number(value: float | int | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    if isinstance(value, int) or float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.{digits}f}"


def percent(value: float | None) -> str:
    return "—" if value is None else f"{round(value * 100)}%"


def _cell(value: Value) -> Cell:
    if isinstance(value, Cell):
        return value
    if value is None:
        return Cell("—", muted=True)
    return Cell(number(value) if isinstance(value, int | float) else str(value))


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _pill(text: str, kind: str) -> str:
    bg, fg = PILLS.get(kind, PILLS["muted"])
    return (f'<span style="display:inline-block;margin:2px 4px 0 0;padding:1px 6px;border-radius:9px;background:{bg};'
            f'color:{fg};font-size:11px;line-height:16px;white-space:nowrap">{_e(text)}</span>')  # fmt: skip


def _td(value: Value, *, right: bool, bold: bool = False, head: bool = False) -> str:
    cell = _cell(value)
    style = ["padding:7px 8px", f"border-bottom:1px solid {LINE}", f"text-align:{'right' if right else 'left'}", "vertical-align:top"]
    if head:
        style += [f"background:{HEAD}", f"color:{MUTED}", "font-size:11px", "font-weight:600", "white-space:nowrap"]
    if bold:
        style.append("font-weight:600")
    if cell.rag in RAG:
        bg, fg, _ = RAG[cell.rag]
        style += [f"background:{bg}", f"color:{fg}"]
    elif cell.muted:
        style.append(f"color:{FAINT}")
    text = _e(cell.text)
    if cell.href:
        text = f'<a href="{_e(cell.href)}" style="color:{LINK};text-decoration:none">{text}</a>'
    if cell.rag in RAG:
        text += f'<div style="font-size:10px;opacity:.85">{RAG[cell.rag][2]}</div>'
    if cell.note:
        text += f'<div style="color:{MUTED};font-size:11px;margin-top:1px">{_e(cell.note)}</div>'
    if cell.pills:
        text += "<div>" + "".join(_pill(t, k) for t, k in cell.pills) + "</div>"
    tag = "th" if head else "td"
    return f'<{tag} style="{";".join(style)}">{text}</{tag}>'


def _table_html(table: Table) -> str:
    if not table.rows:
        return f'<p style="margin:6px 0 0;color:{MUTED}">{_e(table.empty)}</p>'
    head = "".join(_td(h, right=i in table.numeric, head=True) for i, h in enumerate(table.headers))
    body = "".join("<tr>" + "".join(_td(v, right=i in table.numeric) for i, v in enumerate(row)) + "</tr>" for row in table.rows)
    if table.total:
        body += "<tr>" + "".join(_td(v, right=i in table.numeric, bold=True) for i, v in enumerate(table.total)) + "</tr>"
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;'
            f'font-size:12px;margin-top:6px"><tr>{head}</tr>{body}</table>')  # fmt: skip


def _paragraphs_html(parts: list[str]) -> str:
    items = [p[2:] for p in parts if p.startswith("• ")]
    plain = [p for p in parts if not p.startswith("• ")]
    out = "".join(f'<p style="margin:6px 0 0">{_e(p)}</p>' for p in plain)
    if items:
        out += '<ul style="margin:6px 0 0;padding-left:18px">' + "".join(f'<li style="margin:2px 0">{_e(i)}</li>' for i in items) + "</ul>"
    return out


def _section_html(section: Section) -> str:
    badge = (f' <span style="display:inline-block;padding:0 7px;border-radius:9px;background:{HEAD};border:1px solid {LINE};'
             f'color:{MUTED};font-size:11px;font-weight:600">{section.count}</span>') if section.count is not None else ""  # fmt: skip
    body, pending = "", []
    for part in section.parts:
        if isinstance(part, Table):
            body += _paragraphs_html(pending) + _table_html(part)
            pending = []
        else:
            pending.append(part)
    body += _paragraphs_html(pending)
    return f'<div style="margin-top:22px"><div style="font-size:14px;font-weight:600">{_e(section.title)}{badge}</div>{body}</div>'


def _tiles_html(tiles: list[tuple[str, str, str | None]]) -> str:
    if not tiles:
        return ""
    width = f"{100 // len(tiles)}%"
    cells = "".join(
        f'<td style="width:{width};padding:10px 12px;border:1px solid {LINE};background:{HEAD};vertical-align:top">'
        f'<div style="color:{MUTED};font-size:11px">{_e(label)}</div>'
        f'<div style="font-size:20px;font-weight:600;margin-top:2px">{_e(value)}</div>'
        + (f'<div style="color:{MUTED};font-size:11px;margin-top:1px">{_e(hint)}</div>' if hint else "")
        + "</td>"
        for label, value, hint in tiles
    )
    return f'<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;margin-top:16px"><tr>{cells}</tr></table>'


def to_html(doc: Document) -> str:
    note = ""
    if doc.what_changed:
        note = (f'<div style="margin-top:16px;padding:10px 12px;border:1px solid {NOTE_LINE};background:{NOTE_BG};border-radius:6px">'
                f'<div style="font-weight:600">What changed in this report</div>{_paragraphs_html(["• " + c for c in doc.what_changed])}</div>')  # fmt: skip
    how = f'<div style="margin-top:26px;color:{MUTED};font-size:11px"><div style="font-weight:600">How we count</div>{_paragraphs_html(["• " + c for c in doc.how_we_count])}</div>'
    footer = _e(doc.footer)
    if doc.app_url:
        footer += f' <a href="{_e(doc.app_url)}" style="color:{LINK};text-decoration:none">Open Beacon</a>'
    return (
        f'<div style="background:#ffffff;padding:16px 0"><div style="max-width:720px;margin:0 auto;padding:0 12px;font-family:{FONT};color:{INK};font-size:13px;line-height:1.45">'
        f'<div style="font-size:18px;font-weight:600">{_e(doc.title)}</div>'
        f'<div style="color:{MUTED};margin-top:2px">{_e(doc.subtitle)}</div>'
        f"{note}{_tiles_html(doc.tiles)}{''.join(_section_html(s) for s in doc.sections)}{how}"
        f'<div style="margin-top:18px;padding-top:10px;border-top:1px solid {LINE};color:{FAINT};font-size:11px">{footer}</div>'
        "</div></div>"
    )


def _text_cell(value: Value) -> str:
    cell = _cell(value)
    text = cell.text
    if cell.rag in RAG:
        text += f" ({RAG[cell.rag][2]})"
    if cell.pills:
        text += " [" + ", ".join(t for t, _ in cell.pills) + "]"
    return text


def _table_text(table: Table) -> list[str]:
    if not table.rows:
        return [table.empty]
    rows = [[_text_cell(v) for v in row] for row in [*table.rows, *([table.total] if table.total else [])]]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(table.headers)]

    def line(cells: list[str]) -> str:
        return "  ".join(c.rjust(w) if i in table.numeric else c.ljust(w) for i, (c, w) in enumerate(zip(cells, widths, strict=True))).rstrip()

    out = [line(table.headers), line(["-" * w for w in widths])]
    out += [line(r) for r in rows[: len(table.rows)]]
    if table.total:
        out += [line(["-" * w for w in widths]), line(rows[-1])]
    return out


def to_text(doc: Document) -> str:
    out = [doc.title, doc.subtitle, ""]
    if doc.what_changed:
        out += ["What changed in this report", *[f"- {c}" for c in doc.what_changed], ""]
    if doc.tiles:
        out += ["  ·  ".join(f"{label}: {value}" + (f" ({hint})" if hint else "") for label, value, hint in doc.tiles), ""]
    for section in doc.sections:
        out.append(section.title + (f" ({section.count})" if section.count is not None else ""))
        for part in section.parts:
            out += _table_text(part) if isinstance(part, Table) else [("- " + part[2:]) if part.startswith("• ") else part]
        out.append("")
    out += ["How we count", *[f"- {c}" for c in doc.how_we_count], ""]
    out.append(doc.footer + (f" {doc.app_url}" if doc.app_url else ""))
    return "\n".join(out).strip() + "\n"


def email(subject: str, doc: Document) -> Email:
    return Email(subject=subject, text=to_text(doc), html=to_html(doc))
