"""Mermaid's own command-line tool, which draws charts as pictures. It's installed in the server image, with Chromium."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

TIMEOUT_SECONDS = 90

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
