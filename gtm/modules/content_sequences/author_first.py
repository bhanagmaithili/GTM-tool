"""An agent's draft lands with its AUTHOR first: a draft of their own (status draft, owned by them), never "in review" with an approver.

The author reads it, edits it or types their own over it, then presses Send for review, which is what starts the kind's approval chain (content.chains.start). This holds for every
kind an agent drafts. It used to be a switch ("Author reads the agent's page draft first", Pillar pages only); the switch is retired, so there is no setting left that does nothing.
A value an admin stored under the old key is simply never read again (nothing is deleted)."""
from __future__ import annotations

READ_FIRST = "Drafted by the agent. Read it, edit it or replace it with your own, then Send for review. It goes on to the approval steps only when you send it."
DRAFT_COMMENT = "Drafted by "  # the event every agent draft starts with: My day reads it to tell an agent draft from the author's own
EDIT_TITLE = "Read and edit the agent's draft"  # the My day row for an agent draft that is still with its author
