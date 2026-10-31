"""The two deal-cycle flowcharts on Settings → Prompts, drawn by the server's own mermaid-cli. Rakesh keeps the sources in Drive, and a copy of each lives beside this file."""
from __future__ import annotations

import asyncio
import base64
import logging
from pathlib import Path

from pydantic import BaseModel

from gtm.integrations.mermaid_cli import MermaidError, Renderer, render_png
from gtm.modules.prompts.deal_catalog import FLOWCHARTS, Flowchart

logger = logging.getLogger(__name__)
_FOLDER = Path(__file__).parent / "flowcharts"
_drawn: dict[str, str] = {}
_lock = asyncio.Lock()


class FlowchartImage(BaseModel):
    key: str
    title: str
    source_url: str
    image: str | None
    error: str | None


class FlowchartList(BaseModel):
    charts: list[FlowchartImage]


async def _image(chart: Flowchart, render: Renderer) -> tuple[str | None, str | None]:
    """Drawn once per server: it takes seconds, and the sources change with a release."""
    if chart.key in _drawn:
        return _drawn[chart.key], None
    try:
        picture = await render((_FOLDER / f"{chart.key}.mmd").read_text())
    except MermaidError as error:
        logger.warning("A flowchart couldn't be drawn: %s", error)
        return None, "This chart couldn't be drawn here. The link opens its source."
    _drawn[chart.key] = f"data:image/png;base64,{base64.b64encode(picture).decode()}"
    return _drawn[chart.key], None


async def images(render: Renderer = render_png) -> FlowchartList:
    async with _lock:
        charts = []
        for chart in FLOWCHARTS.values():
            image, error = await _image(chart, render)
            charts.append(FlowchartImage(key=chart.key, title=chart.title, source_url=chart.url, image=image, error=error))
    return FlowchartList(charts=charts)
