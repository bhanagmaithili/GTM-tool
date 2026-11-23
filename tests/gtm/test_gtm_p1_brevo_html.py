"""The Brevo newsletter draft is rendered by the website's own renderer (page_html), so everything the rich editor writes arrives as HTML, not as literal marks. Gmail/outreach linked_html is untouched."""
from __future__ import annotations

from types import SimpleNamespace

from gtm.integrations.gmail import linked_html
from gtm.modules.content import tool_publish_brevo as brevo

EDITOR = """Subject: What changed in November

## What shipped

### The short version

We made **setup** faster, *much* faster. Read [the notes](https://www.beacon.li/notes).

- First point
- Second point

1. Step one
2. Step two

> Customers told us it saves a week.

| Plan | Price |
| --- | --- |
| Pro | $10 |

---

![Team photo](https://cdn.beacon.li/team.png)

[bad link](javascript:alert(1)) <script>alert('x')</script>
"""


def _html(body: str) -> str:
    return brevo.html_of(SimpleNamespace(body=body))


def test_everything_the_editor_writes_arrives_as_html_and_unsafe_things_stay_inert():
    out = _html(EDITOR)
    assert "<h3>What shipped</h3>" in out and "<h4>The short version</h4>" in out
    assert "<strong>setup</strong>" in out and "<em>much</em>" in out and '<a href="https://www.beacon.li/notes">the notes</a>' in out
    assert "<ul><li>First point</li><li>Second point</li></ul>" in out and "<ol><li>Step one</li><li>Step two</li></ol>" in out
    assert "<blockquote><p>Customers told us it saves a week.</p></blockquote>" in out
    assert "<table><thead><tr><th>Plan</th><th>Price</th></tr></thead><tbody><tr><td>Pro</td><td>$10</td></tr></tbody></table>" in out and "<hr>" in out
    assert '<img src="https://cdn.beacon.li/team.png" alt="Team photo">' in out
    assert "href=\"javascript" not in out and "<script>" not in out and "&lt;script&gt;" in out  # the unsafe link is words, the script is text
    for mark in ("##", "**", "![", "| ---"):
        assert mark not in out


def test_the_subject_line_is_still_dropped_and_an_empty_body_stays_empty():
    assert "What changed in November" not in _html(EDITOR) and _html("Subject: Only a subject") == "" and _html("") == ""
    assert _html("Hello team,\n\nSee below.") == "<p>Hello team,</p>\n<p>See below.</p>"


def test_gmail_and_outreach_linked_html_is_unchanged():
    out = linked_html("Hi **Ann**,\nSee [the guide](https://x.example/g).")
    assert "<strong>Ann</strong>" in out and "<br>" in out and '<a href="https://x.example/g">the guide</a>' in out and "<p>" not in out  # line breaks as <br>, no paragraph blocks, as before
