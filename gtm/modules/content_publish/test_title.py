"""ONE rule for what a test piece looks like on the NEW screens (Pieces, Publish, the piece page, and My Day through the same helper): the title CONTAINS the word TEST, any case, as a whole word. "Dec 4 TEST employee share post" and "[TEST] kit" are tests; "Testing", "Contest" and "latest" are not.
The old screens keep their own prefix rule (content/queues.is_test_title); nothing here changes them."""
from __future__ import annotations

import re

_TEST_WORD = re.compile(r"(?<![A-Za-z0-9])test(?![A-Za-z0-9])", re.IGNORECASE)


def looks_like_test(title: str | None) -> bool:
    return bool(_TEST_WORD.search(title or ""))
