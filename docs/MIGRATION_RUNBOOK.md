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
2. Import the folder (M2b) or press "Sheets are in". M3 waits for one of them, and starts by itself at Sunday noon if neither has happened.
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

Deploy, confirm the snapshot on Settings → Migration, and report the counts to Rakesh. Confirming only does M0 and M1: nothing merges until the folder's imported, "Sheets are in" is pressed or Sunday noon comes. M0 to M5 are CRM-only.

## 6. Studio jobs wait

M6 to M8 stay at `dry_run_done` until Rakesh clicks their buttons on Settings → Migration (spec 31.16). Nothing else starts them.

- **Start intent (M6):** after the intent signal settings, which come in the next spec version.
- **Start re-sourcing (M8):** optional, for companies with no real domain.
- **Start prospecting (M7):** locked until M2b is done and M3 to M5 have run again over what it imported. Read the estimate first. The spend it shows is a ceiling from the per-account guards.

### Prospecting in two parts (spec 31.17)

What M7 may run on: open deals at Demo scheduled, Demo done or Qualified lead, a Marketing leads deal, and accounts with an AE or SDR and no deal. POC and later, past stages, parked accounts and unassigned accounts are left out, and the panel counts them by reason.

What it does: no contacts is `new`, 1 or 2 is `fill`, 3 or more with something missing is `enrich` (no search), and 3 or more with nothing missing is `skip`.

1. Compare the panel with the 31 Oct export after M2b. The page shows each export number beside the CRM's, for the run and for the older accounts on their own (spec 31.18). Report any big difference in the handoff doc.
2. In the Start prospecting dialog, leave "Hold accounts owned by" empty for this migration: Bhavya's sheet is imported, so nobody is held (spec v3.5). The list stays for later runs, and each side of the estimate follows what's ticked.
3. Start runs Part 1. Held accounts show "held - waiting for rep data" here and in the account list. M6 isn't held.
4. When the late sheet arrives, add it to the folder and read it again. Only new or changed files are offered, and M3 to M5 run again over them.
5. Release held accounts (Rakesh only) opens the estimate for the held accounts, then runs only them. It stays locked until M3 to M5 have caught up.

Older accounts (spec 31.18): M5 sends an account with no live deal to Annie as `older_review` if the latest of its SDR's date, its AE's date and its created date is before 2026-09-01. Marketing leads count as no deal, so one beside a past-stage deal leaves the account past. The AE's date comes from the audit trail, so an assignment before the trail began counts as no date. M7 never takes them, and M6 checks them after Agency. In Sales Account Sourcing, Account Research, "Older accounts to review", Approve runs one through normal prospecting with the credit guards and no start button (production only; it waits on staging). Stopping M7 stops those runs too. Not now and Drop spend nothing. They get no Monday drafts unless approved.

The 10-token guard reads the lowest `moltsets_tokens_left` in the last run that reported one, from its total and from each account's usage. It arrives when a run ends, so up to three batches already in Studio finish after it trips. After a top-up nothing runs to report the new figure, so M7 stays paused: lower "Stop at this many phone tokens left" below the last figure, let one batch report the new count, then put it back to 10.

M4 needs Instantly (`secrets.instantlyApiKey`), and only reads from it. While M4 is stopped M5 can't run, so there's no estimate and Start prospecting stays locked.

If a worker restarts mid-tick, jobs pick up within about seven minutes: the lease lapses within five and a tick starts every two. If no worker has run for ten minutes, the page says so. M2 shows running until Sunday noon, as sheets can still come, so that alone doesn't mean anything is stuck.

M10 starts on Part 1 and adds the held accounts' drafts once they've run. An account with an open deal gets no cold campaign drafts.

M2b reads the existing-data folder: paste its link on Settings → Migration under "Import existing data folder". The folder has to be shared with whoever pastes it, and they need Google connected in Settings. The worker lists it within two minutes, you untick anything that shouldn't go in, and it imports. Reading a folder again locks prospecting until what's new is in. If nothing's new, it goes straight back to done. Undoing a file's batch makes that file new again.

What M2b does with a row, so nobody has to guess when reading the Unmatched list:

- A file goes in as a rep's sheet if its name says whose it is, or if it's in that rep's Drive. You can change it before importing. A company the CRM doesn't have comes in owned by them, and the CRM's owner stays on one it does have. Accounts on more than one rep's sheet are listed in M2b's report.
- A blank company is the row above's, until the next blank line or account. A tab with no company column takes it from each person's work email, then from the rest of their block.
- Phones marked "d+" are direct lines and "m+" are mobiles, whichever column they're in. The mobile becomes the main number, with the other beside it.
- A tab with companies and no people columns is "Accounts only": each row links to a company or creates one, with no contact, and its Status and other columns go on the account's log. A name with no domain gets a `.unknown` placeholder for M8, and takes its real domain as soon as a row shows it. Contact tabs in a file go in before its account lists.
- Read me, research and investor tabs start as Skip and unticked. Ticking one imports it.
- A tab called "Need Prospecting" means M7 only enriches those contacts, with no search, whatever else the account lacks. A "Dump" or "Only for Tracking" tab adds no owner to a new company, so it's never prospected. A Read me tab is shown and not imported.
- Someone whose email is at a different company waits with a flag, as they may have moved. Choose company places them.
- Personal addresses (Gmail, Hotmail, ProtonMail and so on) are kept in `enrichment_data.sheet_extra.personal_email`, never in the email field, so nothing can send to them.
- Rows the database refuses stop M2b with a count. Read them on the list, then resume.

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
