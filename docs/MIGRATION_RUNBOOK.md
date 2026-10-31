# Migration runbook (spec 31.15)

The order for taking this build to production: staging rehearsal, then a fresh backup, then the production deploy on Rakesh's go. Each deploy and production run needs his word. What's left for him afterwards is in section 8.

The reference backups are in the "GTM CRM prod backups" Drive folder, owned by sarthak@beacon.li. They hold customer, contact and user data, including email connection records. Keep them only in that folder and on the database hosts that restore them. Delete local copies after the restore, and never print credentials or tokens from them.

| File | Use it for |
|---|---|
| `beacon-prod-20261031-080532Z.dump` | Rehearsal restore, M0 counts, rollback point |
| `beacon-prod-20261031-080532Z.txt` | Checksum and expected row counts |
| `staging-before-prod-copy-2026-10-28.dump` | Only to put staging back. Never restore it into production or use it as a source |

## 1. Check the backup

Do this at the start of the staging rehearsal, on the database host that will restore it (spec 31.15, step 1). Download the dump there, not to a laptop, and delete the local copy after the restore. Drive's size and manifest already match, but the file's own checksum hasn't been verified yet.

```bash
scripts/verify_prod_backup.sh beacon-prod-20261031-080532Z.dump beacon-prod-20261031-080532Z.txt
```

It must be 50,643,866 bytes with sha256 `eae741ad5dd7eafe3c788df9263173319faa6642c270465314ca83e861c5d968`. If either differs, stop and tell Rakesh.

## 2. Rehearse on staging

```bash
pg_restore --clean --if-exists --no-owner --no-acl -U beacon -d beacon beacon-prod-20261031-080532Z.dump
scripts/verify_prod_backup.sh beacon-prod-20261031-080532Z.dump beacon-prod-20261031-080532Z.txt "$RESTORED_DATABASE_URL"
alembic upgrade head
```

Production is at alembic 155, so this runs every migration from 156 to head. Then on Settings → Migration:

1. Confirm the snapshot. M0 compares the counts with the dump.
2. Press "Sheets are in", or let Saturday noon pass.
3. Let M3, M4 and M5 run. Each writes its dry run first. M3 stops before merging anything if a batch would merge more than 25% of its contacts, if any merge group has more than 5 records, or if a merge crosses company domains with no matching LinkedIn link. If it stops, read its report before changing a line. Note what it stopped on, as the lines were set before anyone had counted real duplicates.
4. Read "Done means" items 2 to 4, and note how long each job took from its row.
5. Try Undo on M3, then Resume it.

Fix anything that fails before touching production.

## 3. M0's baseline

Expected at the start: companies 1,700; contacts 6,967; deals 776; deal_contacts 3,214; activities 62,123; meetings 1,869; call_recordings 7,390; tasks 3,830; outreach_sequences 3,049; users 24.

Keep the older backup tables (`*_backup_121`, `*_backup_123`, `*_backup_124`, `*_backup_131`). No job drops them.

## 4. Take a fresh backup

Right before deploying to production:

```bash
KUBECONFIG=<path> scripts/backup_prod_postgres.sh <private folder>
```

Upload the dump and its manifest to the same Drive folder, then delete the local copies.

## 5. Start the migration

Deploy, confirm the snapshot on Settings → Migration, and report the counts to Rakesh. M0 to M5 are CRM-only.

## 6. Studio jobs wait

M6 to M8 stay at `dry_run_done` until Rakesh clicks "Start Studio runs". The intent signal settings come in the next spec version, before that.

## 7. Rollback

If a job damages data and "Undo batch" can't fix it:

1. Press "Stop all jobs" on Settings → Migration. Rakesh and DK get an email.
2. Only with Rakesh's approval, restore the newest pre-migration dump into production with the same `pg_restore` command.
3. Email rakesh@beacon.li and dk@beacon.li with what happened.

## 8. After the migration: Rakesh's checklist

The first item is Rakesh's alone, and the deploy in it needs his word like any other.

- [ ] **Calendar write access.** Until this is done, approved invites fail with the "Reconnect Google" message, and reconnecting won't fix it yet because the CRM isn't asking for the scope.
  1. Add `https://www.googleapis.com/auth/calendar.events` to the OAuth consent screen.
  2. Set `GOOGLE_CALENDAR_WRITE_SCOPE=true` on the backend and deploy.
  3. Have every rep reconnect Google in Settings. Their existing tokens can only read calendars.
  4. Approve one invite on a test deal, and check it's on the calendar.
- [ ] **AE daily briefing.** Paste the Google Chat webhook in Settings → Notifications → AE daily briefing. Until then the chat post is skipped, and the briefing still goes to the bell and email.
- [ ] **Deal folders.** John and Annie get edit access to each new deal folder in the AE's Drive. When someone leaves, transfer their Drive before deleting the account, as files go with their owner.
