"""Every tool the CRM can read, by key. Order is the order the screen lists them."""

from __future__ import annotations

from gtm.modules.tool_sync.brevo_spec import SPEC as BREVO
from gtm.modules.tool_sync.g2_spec import SPEC as G2
from gtm.modules.tool_sync.spec import ToolSpec

SPECS: dict[str, ToolSpec] = {s.tool: s for s in (BREVO, G2)}
