"""G2 answers 406 Not Acceptable unless the request asks for the JSON:API type: the client sends it on every read."""
from __future__ import annotations

import httpx

from gtm.integrations.g2 import G2


async def test_every_g2_read_asks_for_the_json_api_type_and_a_406_is_what_any_other_gets():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        if request.headers.get("accept") != "application/vnd.api+json":
            return httpx.Response(406)
        if request.url.path.endswith("/survey-responses"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, json={"data": {"attributes": {"name": "Beacon"}}})

    client = G2("TOK", "99", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await client.product())["name"] == "Beacon" and await client.review_days() == []
    assert len(seen) == 2 and all(h["accept"] == h["content-type"] == "application/vnd.api+json" for h in seen)
