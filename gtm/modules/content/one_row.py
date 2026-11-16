"""X-11: one row per piece of work on the Marketing My day.

When a piece is in Review & send, the PIECE is the row, so the creators below stop making a second row (a task) for the same action: the sequence runner's review/approve/publish step tasks
and the staged page's "Deploy in Framer" task. The Measure task and the audit finding's task stay the row (the card and the finding only link to their task); theme_request and agent-failure
Draft tasks stay (no piece action); events are untouched; open tasks that already exist are never deleted or dismissed.

Flip to False to bring the second rows back in one line. Keep it True only once GET /marketing/my-day is live: dedupe first, then remove creators (CRM Agent's condition).
"""
ONE_ROW = True

PIECE_ROW_KINDS = ("review", "approve", "publish")  # sequence step kinds whose action is done on the piece in Review & send
