"""The one-time tone read of replies already in the CRM (R12). Shows what it would do unless told to apply: a spreadsheet, nothing stored.

Which: every campaign enrollment with a reply (``replied_at``), with the words of the person's latest reply (an email or a LinkedIn message
logged as ``reply_received``). The tone read (outreach/reply_tone.py) judges those words and the sheet shows, one row per reply: campaign, the step
replied to, person, account, rep, date, the reply text (trimmed), the agent's category if one was stored, the tone, how sure, why, whether a rep's
own tag exists (it wins), and what the funnel would count it as. The dry run costs one small model call per reply and changes nothing.

--apply reads the file that was approved, never a fresh read: it writes ``reply_outcome`` for exactly the
rows in it whose "Apply" cell is not "no", skips any person a rep has tagged, never touches ``reply_tone``, ``stop_reason``, a campaign's status or
sends anything, and does nothing for a row already filled, so it can be run twice. What each row held before goes in ``<file>.before.csv``, so a
reversal can restore it. Run through the Data session, and only on Rakesh's own word after he has looked at the sheet.

    python -m gtm.tools.reply_tone_backfill --out /data/reply-tone-dry-run.xlsx          # the sheet, changing nothing
    python -m gtm.tools.reply_tone_backfill --apply /data/reply-tone-dry-run.xlsx        # write what the sheet shows
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import uuid
from collections.abc import Awaitable, Callable

from openpyxl import Workbook, load_workbook
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.analytics.campaign_funnel import reply_outcome
from gtm.modules.outreach import reply_tone
from gtm.platform.db import get_engine, get_session_factory

HEAD = ["Enrollment", "Campaign", "Step replied to", "Person", "Account", "Rep", "Replied on", "Reply (trimmed)", "Agent category", "Tone", "Sure?", "Why", "Rep's own tag", "Funnel would count", "Apply"]
SHOWN_CHARS = 500
Reader = Callable[[AsyncSession, str | None], Awaitable[reply_tone.Read | None]]

_REPLIES = text("""
SELECT e.id AS enrollment_id, s.name AS campaign, c.first_name || ' ' || c.last_name AS person, co.name AS account, u.name AS rep, e.replied_at, e.reply_tone, e.reply_outcome, e.stop_reason,
       a.id AS activity_id, a.content, a.metadata->>'reply_category' AS category,
       (SELECT r.step_number || ' ' || r.kind FROM sequence_step_runs r WHERE r.enrollment_id = e.id AND r.status IN ('sent', 'done') AND r.kind IN ('email', 'linkedin')
          AND r.done_at <= e.replied_at ORDER BY r.done_at DESC LIMIT 1) AS step
FROM enrollments e
JOIN sequences s ON s.id = e.sequence_id
JOIN contacts c ON c.id = e.contact_id
LEFT JOIN companies co ON co.id = c.company_id
LEFT JOIN users u ON u.id = e.sender_id
LEFT JOIN LATERAL (SELECT id, content, metadata FROM activities WHERE contact_id = e.contact_id AND metadata->>'event_type' = 'reply_received' AND content IS NOT NULL
                   ORDER BY created_at DESC LIMIT 1) a ON true
WHERE e.replied_at IS NOT NULL
ORDER BY e.replied_at
""")


async def dry_run(session: AsyncSession, out: str, reader: Reader = reply_tone.read) -> int:
    """Writes the sheet and returns how many replies are in it. Reads the words, calls the model, stores nothing."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Replies"
    sheet.append(HEAD)
    count = 0
    for row in (await session.execute(_REPLIES)).all():
        found = await reader(session, row.content) if row.content else None
        outcome = reply_outcome(row.reply_tone, row.stop_reason, found.outcome if found else None)
        sheet.append([
            str(row.enrollment_id), row.campaign, row.step, row.person, row.account, row.rep, row.replied_at.strftime("%Y-%m-%d %H:%M") if row.replied_at else None,
            (row.content or "(no reply text found)")[:SHOWN_CHARS], row.category, found.tone if found else "not read", found.confidence if found else None, found.why if found else None,
            row.reply_tone, outcome, "no" if row.reply_tone or row.reply_outcome else "yes",
        ])  # fmt: skip
        count += 1
    book.save(out)
    await session.rollback()  # nothing is stored, not even the model calls' usage rows
    return count


async def apply(session: AsyncSession, path: str) -> int:
    """Writes the sheet's rows, and only them. Returns how many people were filled."""
    sheet = load_workbook(path, read_only=True).active
    rows = [dict(zip(HEAD, values, strict=False)) for values in sheet.iter_rows(min_row=2, values_only=True)]
    before = []
    filled = 0
    for row in rows:
        if str(row["Apply"]).lower() == "no" or row["Tone"] not in ("positive", "negative", "neutral"):
            continue
        outcome = row["Tone"] if row["Sure?"] != "low" else "neutral"
        current = (await session.execute(text("SELECT reply_tone, reply_outcome FROM enrollments WHERE id = :id"), {"id": uuid.UUID(row["Enrollment"])})).first()
        if current is None or current.reply_tone or current.reply_outcome:
            continue
        before.append([row["Enrollment"], current.reply_tone, current.reply_outcome])
        await session.execute(text("UPDATE enrollments SET reply_outcome = :outcome WHERE id = :id AND reply_outcome IS NULL AND reply_tone IS NULL"), {"id": uuid.UUID(row["Enrollment"]), "outcome": outcome})
        filled += 1
    with open(f"{path}.before.csv", "w", newline="") as handle:
        csv.writer(handle).writerows([["enrollment", "reply_tone_before", "reply_outcome_before"], *before])
    await session.commit()
    return filled


async def main(out: str | None, approved: str | None) -> None:
    async with get_session_factory()() as session:
        if approved:
            print(f"Filled {await apply(session, approved)} people from {approved}. What they held before is in {approved}.before.csv.")
        else:
            print(f"{await dry_run(session, out or 'reply-tone-dry-run.xlsx')} replies read. Nothing was stored.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="Where the sheet goes (the dry run).")
    parser.add_argument("--apply", metavar="SHEET", help="Write the rows of this approved sheet.")
    args = parser.parse_args()
    asyncio.run(main(args.out, args.apply))
