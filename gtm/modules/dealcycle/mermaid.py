"""Turning a document's charts into pictures (spec 33.16). Mermaid's own command-line tool draws them, and it's installed in the server image."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

_BLOCK = re.compile(r"```mermaid[^\n]*\n(.*?)```", re.S | re.I)
TIMEOUT_SECONDS = 90
LEGEND = (
    '<table><tr><td bgcolor="#d1fae5">Beacon executes</td><td bgcolor="#dbeafe">Beacon + your sign-off</td><td bgcolor="#ede9fe">Beacon triggers, your system executes</td>'
    '<td bgcolor="#e5e7eb">Already automated today</td><td bgcolor="#ffedd5">Customer-owned</td><td bgcolor="#fee2e2">Needs more detail</td></tr></table>'
)

Renderer = Callable[[str], Awaitable[bytes]]


class MermaidError(Exception):
    pass


async def render_png(code: str) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source, target, config = Path(folder, "chart.mmd"), Path(folder, "chart.png"), Path(folder, "puppeteer.json")
        source.write_text(code)
        # Inside a container Chromium's own sandbox can't start.
        config.write_text(json.dumps({"args": ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"], "executablePath": os.environ.get("PUPPETEER_EXECUTABLE_PATH") or "/usr/bin/chromium"}))
        try:
            process = await asyncio.create_subprocess_exec(
                "mmdc", "-i", str(source), "-o", str(target), "-b", "white", "-s", "2", "-p", str(config), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, env={**os.environ, "HOME": folder},
            )  # fmt: skip
        except FileNotFoundError as error:
            raise MermaidError("mermaid-cli isn't installed on this server.") from error
        try:
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=TIMEOUT_SECONDS)
        except TimeoutError as error:
            process.kill()
            raise MermaidError("The chart took too long to draw.") from error
        if process.returncode != 0 or not target.exists():
            raise MermaidError(f"The chart couldn't be drawn: {stderr.decode(errors='ignore')[:200]}")
        return target.read_bytes()


async def with_pictures(markdown_text: str, renderer: Renderer) -> tuple[str, list[str]]:
    """Each chart becomes its picture and the colour legend. One that won't draw stays as code, and the AE's told."""
    flags: list[str] = []
    parts: list[str] = []
    last = 0
    for number, found in enumerate(_BLOCK.finditer(markdown_text), start=1):
        parts.append(markdown_text[last : found.start()])
        last = found.end()
        try:
            image = base64.b64encode(await renderer(found.group(1))).decode()
        except MermaidError as error:
            flags.append(f"Chart {number} couldn't be drawn, so it's still code in the doc. {error}")
            parts.append(found.group(0))
            continue
        parts.append(f'\n\n<p><img src="data:image/png;base64,{image}" alt="Chart {number}"></p>\n\n{LEGEND}\n\n')
    parts.append(markdown_text[last:])
    return "".join(parts), flags
