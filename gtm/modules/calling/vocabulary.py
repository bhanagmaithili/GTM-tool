"""The calling tools and the starting rules (spec 54.1, 54.2)."""
from __future__ import annotations

PHONE, AIRCALL = "phone", "aircall"
TOOLS = (PHONE, AIRCALL)
TOOL_LABELS = {PHONE: "Phone", AIRCALL: "Aircall"}
# Rakesh, 3 Nov: the US and India keep today's phone flow, everywhere else opens Aircall. An admin edits these.
STARTING_RULES = [{"countries": ["US"], "tool": PHONE}, {"countries": ["IN"], "tool": PHONE}]
STARTING_DEFAULT = AIRCALL
# A call the CRM started through Aircall meets Aircall's own report of it within this long.
DIAL_MATCH_MINUTES = 30
