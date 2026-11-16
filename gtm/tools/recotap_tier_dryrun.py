"""Dry run of sending the ABM tier to Recotap: the exact payloads the daily push would send, for the accounts that have a tier. Sends nothing, creates nothing in Recotap, changes nothing.

python -m gtm.tools.recotap_tier_dryrun --csv recotap-tier.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys

import gtm.app  # noqa: F401  so every table is known
from gtm.platform.db import get_engine, get_session_factory


async def main(path: str | None) -> int:
    from app.services.recotap import push_crm_status

    async with get_session_factory()() as session:
        out = await push_crm_status(session, dry_run=True, with_tier=True)
        await session.rollback()
    rows = [
        r
        for r in out["results"]
        if out["abm_tier"]["field_key"]
        and out["abm_tier"]["field_key"] in ((r.get("payload") or {}).get("customFields") or {})
    ]
    print(
        json.dumps(
            {
                "accounts_with_tier": out["abm_tier"]["accounts_with_tier"],
                "would_send_tier": len(rows),
                "custom_field_key": out["abm_tier"]["field_key"],
                "left_out": out["abm_tier"]["left_out"],
                "dry_run": out["dry_run"],
            }
        )
    )
    if path:
        with open(path, "w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["domain", "name", "payload"])
            writer.writerows([[r.get("domain"), r.get("name"), json.dumps(r.get("payload"))] for r in rows])
    await get_engine().dispose()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", help="write the payload list here")
    sys.exit(asyncio.run(main(parser.parse_args().csv)))
