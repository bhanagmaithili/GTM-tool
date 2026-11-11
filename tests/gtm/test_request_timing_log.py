"""One log line per request: method, route template, status, milliseconds, and nothing from the query string."""
from __future__ import annotations

import logging
import re


def test_a_request_logs_its_route_template_and_time_but_not_what_was_asked(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.main"):
        client.get("/api/v2/accounts/search-terms", params={"q": "secret one, secret two"})
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("request ")]
    assert any(re.fullmatch(r"request GET /accounts/search-terms 40[13] \d+ms", line) for line in lines), lines
    assert not any("secret" in line for line in lines)
