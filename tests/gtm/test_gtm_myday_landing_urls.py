"""Where My day's queue lines land (R5.1): every producer payload url is a path the router registers, on the tab it means."""
from __future__ import annotations

import re
from pathlib import Path

from gtm.modules.alerts import evaluate
from gtm.modules.intake import unassigned_notice

APP = Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.tsx"


def _routes() -> list[re.Pattern[str]]:
    paths = re.findall(r'path="([^"]+)"', APP.read_text())
    return [re.compile("^/" + re.sub(r":[A-Za-z]+", "[^/]+", p.strip("/")) + "$") for p in paths if p != "*"]


def _registered(url: str) -> bool:
    return any(r.match(url.split("?")[0].split("#")[0]) for r in _routes())


def test_the_unassigned_notice_opens_the_marketing_leads_list_not_the_dashboard():
    path = unassigned_notice.PATH
    assert path.startswith("/accounts?") and "origin=marketing" in path and "ae=__unassigned__" in path and "sdr=__unassigned__" in path
    assert "marketing-dashboard" not in path and _registered(path)


def test_the_lead_waiting_alert_opens_the_lead_inbox_itself_not_a_redirect():
    assert evaluate.LEAD_INBOX == "/marketing-inbound" and _registered(evaluate.LEAD_INBOX)


def test_the_event_alerts_open_the_tab_they_mean():
    from pathlib import Path as P

    root = P(__file__).resolve().parents[2] / "gtm" / "modules" / "events"
    assert "?tab=logistics" in (root / "logistics_alerts.py").read_text()
    assert "?tab=accounts" in (root / "accounts_alerts.py").read_text()
    assert '"url": f"/approvals/{row.id}"' in (Path(evaluate.__file__)).read_text()
    for url in ("/events/1?tab=logistics", "/events/1?tab=accounts", "/approvals/1"):
        assert _registered(url)
