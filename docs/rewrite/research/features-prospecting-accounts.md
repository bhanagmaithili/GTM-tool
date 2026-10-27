# Feature inventory: prospects, accounts, companies, import, dial, marketing inbound, sequences

> **Purpose:** part of the rewrite's acceptance checklist. The owner's rule is that every existing feature must exist in the new system (it may work differently). A missed line here is a missed feature, so this list favours completeness over polish.
> **Source:** `frontend/src` on branch `claude/rewrite-plan` (commit 613386b, same frontend as c044107), read on 2026-10-26, with backend checks in `app/` where the UI alone didn't explain a rule.
> **Companion:** shell, pipeline, deals, meetings, tasks, analytics and settings are in `features-pipeline-meetings-admin.md`. Where a page here only opens one of those (deal drawer, Task Center, New deal modal), the line says "hand-off".

## How to read this

- **Line format:** `- [ ] ID — what the user can do — where it lives — API call`. One line per feature.
- **Paths:** relative to `frontend/src` unless they start with `app/` (backend), `frontend/public/`, or `index.css` (`frontend/src/index.css`). `:123` after a path is a line number; `, :456` adds more lines in the same file.
- **API column:** client function plus HTTP path (`{id}` marks a path parameter). `(client-only)` means no server call. `(client rule)` / `(server rule)` mark business rules rather than buttons.
- **Gate tags** (only where something gates by role):
  - `(admin)` = admin or superadmin (`isAdmin`, which follows the effective role, so it respects "view as role").
  - `(AE/SDR)`, `(SDR)` = that role only.
  - `(owner/admin)` = `canEditRecord`: the record's assigned AE or SDR, or admin/superadmin (`lib/recordAccess.ts:4`).
  - `(AE/SDR/admin or owner)` = `canLogCall` (`lib/callAccess.ts:12`).
  - `(admin/AE/SDR)` = `canDeleteProspects` (`lib/recordAccess.ts:7`); marketing and agency can't delete.
  - `(perm:<flag>)` = Settings → role permission flag, e.g. `perm:prospect_migration`.
  - `(server: …)` = the control shows for everyone and the backend enforces the rule.
  - `(mobile)` = phone/tablet-only behaviour.
  - No dev-only UI exists in this scope.
- **ID prefixes:** `PRO` prospects list/board/drawers; `PDT` prospect detail; `ACC` account sourcing and accounts; `ADT` account detail; `CMP` companies; `IMP` import; `DIA` dial; `MKT` marketing inbound and funnel; `SEQ` sequences and outreach; `XC` cross-cutting.
- **Dormant features** use the area prefix with a `-D` suffix (e.g. `ACC-D01`) and are listed only in "Dormant / hidden" at the end.
- **Shared components are listed under one area:**
  - CallRecordingPanel, PreCallIntelPanel, ProgressCell, AddProspectModal, AssignDropdown, filter controls → PRO;
  - CallDispositionDrawer, ContactStatusBar, ProvenanceBar, UnifiedTimeline, LogLinkedInDialog → PDT;
  - BulkReassignUpload → ACC;
  - OutreachDrawer, AddToSequenceButton, CadenceStepAction, LogEmailDialog, ReplyComposer, LifecycleDrawer → SEQ;
  - MarketingChannelSelect, EventChips, EventTagModal, EventTagEditor → MKT.
  - Overlap with the companion file (both lists cover these; drop one side when merging): SearchableCompanySelect (PRO-177), MultiSelectFilter (PRO-178), ViewModeToggle (PRO-181), PagedCards (PRO-182) and EventListEditor plus the shared event list (MKT-029 to MKT-035) are under PIP there; EventChips (MKT-023, MKT-024) is under ANA there.
- **Two parallel implementations are deliberate entries:** the Prospects list has its own inline call drawer and touch loggers (PRO), separate from the shared CallDispositionDrawer / LogLinkedInDialog / LogEmailDialog used on detail pages and Tasks (PDT, SEQ). They behave differently (e.g. "Save & next" and the AI LinkedIn message exist only on the Prospects list), so both are listed.

| Prefix | Live items | Dormant |
|---|---|---|
| PRO | 182 | 9 |
| PDT | 98 | 4 |
| ACC | 104 | 1 |
| ADT | 74 | 6 |
| CMP | 32 | 2 |
| IMP | 11 | 2 |
| DIA | 8 | 0 |
| MKT | 35 | 1 |
| SEQ | 82 | 6 |
| XC (cross-cutting) | 29 | — |

## Prospects (`/prospecting`, `/contacts`, `/marketing-inbound/prospects`)

### Page, visibility and KPI tiles (`pages/Contacts.tsx`)
- [ ] PRO-001 — Open the same Prospects screen at `/prospecting` (sidebar "Prospecting", mobile nav "Prospects", which stays highlighted on `/contacts/*`) or at `/contacts`; it is also the Prospects tab of Marketing Inbound — App.tsx:137, :143; components/layout/MobileNav.tsx:150 — (client-only)
- [ ] PRO-002 — See prospects only: the server hides automated noise (zippy+ test bot, ClickUp placeholders, role mailboxes, placeholder names) unless the prospect was added by hand or by CSV; mis-mapped prospects stay listed with a "Check mapping" badge — pages/Contacts.tsx:830; app/repositories/contact.py:535 — contactsApi.searchPaginated (GET /api/v1/contacts/?prospect_only=true)
- [ ] PRO-003 — Every teammate sees the whole shared prospect list; edits are for the prospect's AE/SDR and admins, while any AE/SDR/admin may log a call on any prospect — pages/Contacts.tsx:2676; app/services/permissions.py:89; app/api/v1/endpoints/contacts.py:696 — (server rule)
- [ ] PRO-004 — KPI tiles: Total prospects, Calls today, Emails opened, LinkedIn touches, Meetings booked, each with a subtitle — pages/Contacts.tsx:2263 — contactsApi.stats (GET /api/v1/contacts/stats); activitiesApi.myCallsToday (GET /api/v1/activities/me/calls-today)
- [ ] PRO-005 — Tile counts cover every prospect matching the current filters (all pages, not just the visible 50); the active tile's own filter is left out so the other tiles keep their counts — pages/Contacts.tsx:787, :837 — contactsApi.stats
- [ ] PRO-006 — Click Emails opened, LinkedIn touches or Meetings booked to filter the list server-side; click again, or click Total prospects, to clear; Enter/Space also work; this tile filter is not saved in the URL — pages/Contacts.tsx:2270 — GET /api/v1/contacts/?emails_opened=true | linkedin_active=true | meetings_booked=true
- [ ] PRO-007 — Calls today is display-only: the signed-in rep's calls since local midnight, refreshed after every saved call — pages/Contacts.tsx:768 — activitiesApi.myCallsToday
- [ ] PRO-008 — Empty states: a tile filter with no matches (with "Show all prospects"), no prospects at all (upload/add hint), no search matches — pages/Contacts.tsx:3776 — (client-only)

### Toolbar: search, template, upload, export, clear, Aircall, add
- [ ] PRO-009 — Search people, title and email (debounced 250 ms) — pages/Contacts.tsx:2390, :1062 — contactsApi.searchPaginated q=
- [ ] PRO-010 — Scope the search to one column: All columns, Name, Email, Company, Title, Phone, LinkedIn — pages/Contacts.tsx:2373 — q_field=
- [ ] PRO-011 — Bulk-search a scoped column by pasting a comma- or newline-separated list; the box grows up to 5 lines, shows "N terms", and the entries are ORed — pages/Contacts.tsx:2356 — q= with q_field=
- [ ] PRO-012 — Choose contains or exact (case-insensitive, whole cell) matching for scoped search — pages/Contacts.tsx:2421 — q_match=
- [ ] PRO-013 — Search is global: it ignores the "My prospects" scope so a rep can find any prospect before claiming it — pages/Contacts.tsx:817 — owner_id omitted while q is set
- [ ] PRO-014 — Filters button shows/hides the filter panel; the panel opens by itself when the URL or saved view carries active filters (the "My prospects" scope alone does not open it) — pages/Contacts.tsx:2448; pages/contacts/useProspectFilters.ts:362 — (client-only)
- [ ] PRO-015 — Download the upload template `beacon-prospect-upload-template.csv` (Company Name, Domain, First Name, Last Name, Title, Email, LinkedIn URL, Mobile Phone, Direct Phone, SDR, AE, Event) with one sample row — pages/Contacts.tsx:2476, :889 — (client-only)
- [ ] PRO-016 — Upload prospects from a .csv or .xlsx file — pages/Contacts.tsx:2490, :911 — contactsApi.importCsv (POST /api/v1/contacts/import-csv, multipart over XHR) (admin, or AE/SDR/marketing with perm:prospect_migration)
- [ ] PRO-017 — Watch upload progress: "Sending file… N%" bar while bytes upload, then an indeterminate "Processing on server" bar — pages/Contacts.tsx:4894 — XHR upload progress events
- [ ] PRO-018 — See an "Upload failed" modal with the server message; for "No rows found" it adds a tip about header names and re-saving Apollo/Sales Nav .xlsx as CSV; Dismiss — pages/Contacts.tsx:4937 — (client-only)
- [ ] PRO-019 — Import rules (server): .csv/.xlsx only; only admins auto-create missing accounts (other roles get those rows flagged); duplicate emails within one file merge; SDR/AE columns assign by teammate email or exact name, and a blank cell means the uploader (SDR uploader → SDR slot, AE → AE slot, admin → unassigned); the Event column tags prospect and account; created accounts share one sourcing batch with ICP enrichment queued — pages/Contacts.tsx:918; app/api/v1/endpoints/contacts.py:915 — POST /api/v1/contacts/import-csv (auto_create_companies=true for admins)
- [ ] PRO-020 — Read the "Prospect upload complete" summary: server message plus Rows, Created, Updated, Warnings and Skipped tiles — pages/Contacts.tsx:5026 — (import response)
- [ ] PRO-021 — See a hygiene warning for rows that look like role mailboxes (support@, info@) or placeholder names; they are imported anyway — pages/Contacts.tsx:5058 — (import response)
- [ ] PRO-022 — See "Account conflicts — not imported": rows whose email already belongs to a different account are listed and never moved — pages/Contacts.tsx:5069 — (import response)
- [ ] PRO-023 — See "New accounts created" (name, domain, prospect count), with a pointer to review them in Account Sourcing — pages/Contacts.tsx:5089 — (import response)
- [ ] PRO-024 — See "Already in CRM" chips for existing accounts the prospects were linked to — pages/Contacts.tsx:5125 — (import response)
- [ ] PRO-025 — Company mapping warning lists unmatched companies; "Enrich account" on one row asks for confirmation, queues it and removes the row — pages/Contacts.tsx:5147, :946 — accountSourcingApi.createManualCompany (POST /api/v1/account-sourcing/companies/manual) (server: admin)
- [ ] PRO-026 — "Enrich all missing companies" (confirm; one request per company) or "Proceed for now" — pages/Contacts.tsx:5207, :968 — accountSourcingApi.createManualCompany
- [ ] PRO-027 — "Export all (N)": download every prospect matching the current filters as `prospects-YYYY-MM-DD.csv`; a toast reports the row count — pages/Contacts.tsx:2520 — contactsApi.exportCsv (GET /api/v1/contacts/export.csv; count from the X-Total-Rows header)
- [ ] PRO-028 — "Export N selected": download only the ticked prospects as `prospects-selected-YYYY-MM-DD.csv` (the server only includes prospects whose account came from Account Sourcing) — pages/Contacts.tsx:2516 — accountSourcingApi.exportContactsCsv (GET /api/v1/account-sourcing/export-contacts?contact_ids=)
- [ ] PRO-029 — "Clear": after a confirm, delete all prospecting contacts, outreach sequences and contact activities while keeping companies; an alert lists per-table counts — pages/Contacts.tsx:2567 — accountSourcingApi.resetData (POST /api/v1/account-sourcing/reset/prospecting) (admin)
- [ ] PRO-030 — "Aircall: On/Off" for this browser: On mounts the app-wide Aircall phone widget and lets call drawers auto-dial; Off is the default — pages/Contacts.tsx:2596, :748; App.tsx:82 — (client-only: localStorage `crm.aircall.enabled` + window event `crm:aircall:toggle`)
- [ ] PRO-031 — "Add Prospect" opens the Add Prospect modal — pages/Contacts.tsx:2613 — (client-only)
- [ ] PRO-032 — Deep link `?new=prospect` (used by the global "+ Prospect" quick-create) opens Add Prospect and removes the param — pages/Contacts.tsx:757; components/layout/Layout.tsx:177 — (client-only)

### Quick views, filters and sort
- [ ] PRO-033 — Quick view "Callbacks due today" (follow-up date = today); click again to clear — pages/Contacts.tsx:2999 — next_followup_after= & next_followup_before=
- [ ] PRO-034 — Quick view "Overdue follow-ups" (follow-up date before today) — pages/Contacts.tsx:3003 — next_followup_before=
- [ ] PRO-035 — Quick view "Never called" (0 calls logged) — pages/Contacts.tsx:3007 — call_attempt_min=0 & call_attempt_max=0
- [ ] PRO-036 — Quick view "Called 3+" — pages/Contacts.tsx:3011 — call_attempt_min=3
- [ ] PRO-037 — Quick view "My prospects" (you hold the AE or SDR slot) — pages/Contacts.tsx:3017 — owner_id=<me>
- [ ] PRO-038 — "Prospects" filter group: All prospects / My prospects selector — pages/Contacts.tsx:3094 — owner_id=
- [ ] PRO-039 — Filter to one company with a searchable picker ("All companies" clears) — pages/Contacts.tsx:3121 — company_id=
- [ ] PRO-040 — Filter by persona: Economic Buyer, Champion, Tech Evaluator, Unknown — pages/Contacts.tsx:3132 — persona=
- [ ] PRO-041 — Filter by event tag (options are the events present in the data, plus "No event"); names are joined with "||" because they can contain commas — pages/Contacts.tsx:3142, :368 — eventsApi.list (GET /api/v1/events); event=
- [ ] PRO-042 — Filter by the account's status (8 statuses plus "No status"); with nothing chosen ("Account: Active") prospects of Not a Fit and DND accounts are hidden, and choosing those statuses shows them — pages/Contacts.tsx:3158, :86 — company_account_status=
- [ ] PRO-043 — Filter by sequence state: Research Needed, Ready, Queued – Instantly, Sent, Replied, Meeting Booked — pages/Contacts.tsx:3167 — sequence_status=
- [ ] PRO-044 — Filter by call disposition: Unreviewed plus all 13 dispositions — pages/Contacts.tsx:3176; lib/prospectWorkflow.ts:15 — call_disposition=
- [ ] PRO-045 — Filter by LinkedIn status: Not contacted, Sent, In mail, Accepted, Follow-up, Meeting booked, Meeting rejected — pages/Contacts.tsx:3185 — linkedin_status=
- [ ] PRO-046 — Filter by call progress-dot colour: No contact yet, Attempted, Follow-up/callback, Meeting booked, Not interested/wrong number — pages/Contacts.tsx:3199, :181 — call_outcome_color=
- [ ] PRO-047 — Filter by email progress-dot colour: Sent (no open), Opened (no reply), Positive reply/meeting, Negative reply — pages/Contacts.tsx:3208, :188 — email_outcome_color=
- [ ] PRO-048 — Filter by email state: Has email, Missing email, Verified, Unverified — pages/Contacts.tsx:3220 — email_state=
- [ ] PRO-049 — Filter by call-attempt bucket: 0, 1, 2, 3, 4+ calls — pages/Contacts.tsx:3236 — call_attempts_bucket=
- [ ] PRO-050 — Filter by number of calls logged (min/max range; presets 1+, 2+, 3–5, 6+) — pages/Contacts.tsx:3248 — call_attempt_min= & call_attempt_max=
- [ ] PRO-051 — Filter by follow-up due date (from/to; presets Overdue, Today, Next 7 days, Next 30 days; whole local days) — pages/Contacts.tsx:3267, :224 — next_followup_after= & next_followup_before=
- [ ] PRO-052 — Filter by last call date (presets Today, Last 7 days, Last 30 days) — pages/Contacts.tsx:3278, :232 — call_last_after= & call_last_before=
- [ ] PRO-053 — Filter by owner (prospects a teammate holds as AE or SDR), including "Unassigned" — pages/Contacts.tsx:3297 — owner_id= (`__unassigned__`)
- [ ] PRO-054 — Filter by AE, including Unassigned — pages/Contacts.tsx:3306 — ae_id=
- [ ] PRO-055 — Filter by SDR, including Unassigned — pages/Contacts.tsx:3315 — sdr_id=
- [ ] PRO-056 — Filter by timezone region (about 32 calling regions, e.g. "ET - Eastern US / Canada"); each region expands to every matching IANA zone and legacy abbreviation, and old short labels in saved URLs are normalised — pages/Contacts.tsx:3326; pages/contacts/timezones.ts:20, :68 — timezone=
- [ ] PRO-057 — Filter by last touch: pick the channel (Call, Email, LinkedIn) and the rep(s) who made the most recent touch; both are needed ("Pick an activity type to apply") — pages/Contacts.tsx:3341 — last_touch_type= & last_touch_rep_id=
- [ ] PRO-058 — Switch between Table and Board view (toggle inside the filter panel; `?view=board`, table is the default) — pages/Contacts.tsx:3383 — (client-only)
- [ ] PRO-059 — Sort: Newest first, Name A → Z, Name Z → A, Company A → Z, Company Z → A (server-side over all rows, stable across pages) — pages/Contacts.tsx:3391; pages/contacts/useProspectFilters.ts:12 — sort_by= & sort_dir=
- [ ] PRO-060 — See "x–y of N" and "Reset" (clears every filter and the tile filter, keeps the view mode) — pages/Contacts.tsx:3491, :3500 — (client-only)
- [ ] PRO-061 — Filters, search, sort, page and view live in URL params (q, qf, qm, sb, pe, seq, acct, ev, call, li, cc, ec, ca, fcmin, fcmax, nfa, nfb, cla, clb, em, owner, ae, sdr, own, tz, ltt, ltr, co, pg, view), so a filtered list is a shareable link — pages/contacts/useProspectFilters.ts:131 — (client-only)
- [ ] PRO-062 — The same params are saved to localStorage `crm.prospecting.filters` (`.marketing` under Marketing Inbound); the URL wins, and a bare-path return (nav link, Back from a prospect) restores the saved view including the page — pages/Contacts.tsx:1046; pages/contacts/useProspectFilters.ts:221 — (client-only)
- [ ] PRO-063 — Any filter, search or sort change returns to page 1, but coming back from a prospect keeps the page — pages/Contacts.tsx:1069 — (client-only)

### Table view
- [ ] PRO-064 — Table of 50 prospects per page with numbered pagers above and below ("Showing x–y of N") — pages/Contacts.tsx:3805, :4503; components/ui/Pagination.tsx:6 — contactsApi.searchPaginated (GET /api/v1/contacts/?skip=&limit=50)
- [ ] PRO-065 — Click a row to open the prospect page `/contacts/:id` — pages/Contacts.tsx:3835 — (client-only)
- [ ] PRO-066 — "Customize table": show or hide any of Name, Company, Title, Email, Progress, Action, Comments, Timezone, AE, SDR, Last Touch (at least one stays visible); the layout is saved in localStorage `crm.contacts.tableColumns` — pages/Contacts.tsx:3409, :615; pages/contacts/formatters.ts:10 — (client-only)
- [ ] PRO-067 — Reorder columns by drag-and-drop or the move-left/right buttons in the Customize menu; Action always renders pinned to the right edge (sticky) — pages/Contacts.tsx:3436, :589, :554 — (client-only)
- [ ] PRO-068 — Saved layouts pick up newly added columns automatically; a one-time migration moved Action next to Progress (flag `crm.contacts.tableColumns.actionMovedLeft`) — pages/contacts/formatters.ts:86; pages/Contacts.tsx:241 — (client-only)
- [ ] PRO-069 — Name cell: initials avatar, name, seniority, persona chip, event chips (the filtered event highlighted), email opens 👁 N, clicks ↗ N, and time since the latest activity — pages/Contacts.tsx:3849 — (client-only)
- [ ] PRO-070 — Rename a prospect inline (first and last name; Enter saves, Escape cancels; both empty is refused) — pages/Contacts.tsx:3899, :643 — contactsApi.update (PUT /api/v1/contacts/{id}) (server: owner/admin)
- [ ] PRO-071 — Company cell: click the name to open the account `/account-sourcing/:id`; "No account" when unmapped — pages/Contacts.tsx:3993 — (client-only)
- [ ] PRO-072 — Rename the account inline from the Company cell; this renames the account for every prospect on it — pages/Contacts.tsx:4007, :684 — companiesApi.update (PUT /api/v1/companies/{id})
- [ ] PRO-073 — Row badges: the account's status when it is Not a Fit, DND or Reach Out Later (with an explanation tooltip), and "Check mapping" when the email domain doesn't match the account — pages/Contacts.tsx:96 — (client-only)
- [ ] PRO-074 — Edit the title inline — pages/Contacts.tsx:4056, :664 — contactsApi.update (server: owner/admin)
- [ ] PRO-075 — Email cell: address with full-address tooltip, green "verified" dot, inline edit, and Call/LI availability pills — pages/Contacts.tsx:4073, :705 — contactsApi.update (server: owner/admin)
- [ ] PRO-076 — Progress cell shows email/call/LinkedIn state (see "Progress cell"); clicking it opens the sequence lifecycle drawer (SEQ-071) — pages/Contacts.tsx:4162 — (hand-off)
- [ ] PRO-077 — Comments cell: latest comment (2 lines) and "N comments · view all", or "Add comment"; click opens the Comments modal — pages/Contacts.tsx:4172 — (client-only)
- [ ] PRO-078 — Timezone cell: click to choose a region, or "Unassigned" to clear; an unknown stored zone stays selectable — pages/Contacts.tsx:4198, :624 — contactsApi.update timezone (owner/admin)
- [ ] PRO-079 — AE and SDR cells: assign or unassign inline (AssignDropdown, PRO-175) — pages/Contacts.tsx:4269 — assignmentsApi.assignContact (PATCH /api/v1/assignments/contact/{id}) (owner/admin)
- [ ] PRO-080 — Last Touch cell: who made the last call, email and LinkedIn touch, and how long ago — pages/Contacts.tsx:4281 — (client-only)
- [ ] PRO-081 — Action cell shows the primary phone, a "+N" badge for extra numbers, and an inline phone edit — pages/Contacts.tsx:4342, :721 — contactsApi.update phone (server: owner/admin)
- [ ] PRO-082 — "Call" (primary number) opens the call drawer; disabled with no phone — pages/Contacts.tsx:4403 — (client-only)
- [ ] PRO-083 — Number menu: call any of the prospect's extra numbers (labelled Primary, Other or the saved label) — pages/Contacts.tsx:4412 — (client-only)
- [ ] PRO-084 — Caption under Call: "N calls · Xm ago" or "No calls yet" — pages/Contacts.tsx:4444 — (client-only)
- [ ] PRO-085 — "Email" opens Gmail compose to the prospect in a new tab — pages/Contacts.tsx:4450 — (client-only)
- [ ] PRO-086 — "Log email" icon opens the email logger (PRO-107) — pages/Contacts.tsx:4458 — (owner/admin)
- [ ] PRO-087 — LinkedIn icon opens the profile (unsafe URLs blocked) — pages/Contacts.tsx:4461 — (client-only)
- [ ] PRO-088 — "Log LinkedIn" icon opens the LinkedIn logger with the current status preselected (PRO-109) — pages/Contacts.tsx:4464 — (owner/admin)
- [ ] PRO-089 — WhatsApp icon opens the WhatsApp logger (PRO-111); needs a phone — pages/Contacts.tsx:4467 — (owner/admin)
- [ ] PRO-090 — ⋯ menu → "Outreach" opens the per-prospect outreach drawer (SEQ-036) — pages/Contacts.tsx:4475, :4867 — (owner/admin; hand-off)
- [ ] PRO-091 — ⋯ menu → "Manual task" opens the Task Center for the prospect; the list reloads after changes — pages/Contacts.tsx:4478, :4870 — TaskCenterModal (hand-off)
- [ ] PRO-092 — ⋯ menu → "Convert to deal" (see "Convert to deal") — pages/Contacts.tsx:4481 — (owner/admin; needs an account)
- [ ] PRO-093 — ⋯ menu → "Delete prospect" (same confirm and cascade as PRO-101) — pages/Contacts.tsx:4484 — contactsApi.delete (DELETE /api/v1/contacts/{id}) (admin/AE/SDR)

### Board view (`pages/contacts/ContactsBoardView.tsx`)
- [ ] PRO-094 — Board view groups the current page's prospects into columns by account status (8 statuses, "No account status", then any others), each with a count; cards show name, title or company, company, Callable/No phone, Email/No email and an SDR icon with tooltip; click opens the prospect; no drag-and-drop; desktop only — pages/contacts/ContactsBoardView.tsx:13; pages/Contacts.tsx:3768 — (client-only, uses the loaded page)

### Selection and bulk actions
- [ ] PRO-095 — Select prospects with row checkboxes or the header "select all visible" (any signed-in user) — pages/Contacts.tsx:3811, :579 — (client-only)
- [ ] PRO-096 — Selection bar (always shown for SDRs, otherwise once something is selected): "N selected", "Select visible page"/"Clear page", "Clear" — pages/Contacts.tsx:3525 — (client-only)
- [ ] PRO-097 — "Select visible company…" adds every prospect of one account on the current page — pages/Contacts.tsx:3561, :1312 — (client-only)
- [ ] PRO-098 — Selection survives paging, so a rep can select across pages; any filter change clears it — pages/Contacts.tsx:1101 — (client-only)
- [ ] PRO-099 — "Assign all N…": assign every prospect matching the filters (all pages) to a teammate in the SDR or AE slot; the toast reports updated, skipped (permissions) and account owner slots back-filled; the server refuses with 409 if the matching count changed since the modal opened — pages/Contacts.tsx:3585, :4969, :511 — assignmentsApi.assignContactsByFilter (PATCH /api/v1/assignments/contacts/by-filter, body expected_total) (server: admin, or self-claim in your own role)
- [ ] PRO-100 — Assignment side effects stated in the modal: an SDR hand-off resets outreach progress; accounts without an owner inherit it — pages/Contacts.tsx:4974 — (server rule)
- [ ] PRO-101 — Delete selected prospects after a confirm that spells out the cascade (sequence enrollments, tasks, reminders, stakeholder links and call/LinkedIn recordings removed; activity history and deals kept; irreversible); the toast reports records skipped — pages/Contacts.tsx:3631, :1361 — contactsApi.delete (DELETE /api/v1/contacts/{id}) or contactsApi.bulkDeleteByIds (POST /api/v1/contacts/bulk-delete) (admin/AE/SDR)
- [ ] PRO-102 — "Add to event": tag the selected prospects and their accounts with an event (EventTagModal, MKT-025); toast with counts; the event filter options refresh — pages/Contacts.tsx:3652, :2021, :6512 — eventsApi.tag (POST /api/v1/events/tag)
- [ ] PRO-103 — "Add to sequence": pick a sequence (name, step count, Team tag) and enroll each selected prospect in turn; every failure is reported as "skipped (already in a sequence)"; "No sequences yet" hint — pages/Contacts.tsx:3673, :2032, :2044, :6519 — sequencesApi.list (GET /api/v1/sequences); sequencesApi.enroll (POST /api/v1/sequences/enroll)
- [ ] PRO-104 — "Add follow-up": due date/time (default tomorrow 10:00 local) and optional note (default "Follow-up"); creates one reminder per prospect and sets each prospect's next follow-up, in one transaction — pages/Contacts.tsx:3694, :2081, :6446 — remindersApi.createBulk (POST /api/v1/reminders/bulk)
- [ ] PRO-105 — "Claim selected as SDR" — pages/Contacts.tsx:3715, :1343 — assignmentsApi.bulkAssignContacts (PATCH /api/v1/assignments/bulk-contacts, role=sdr) (SDR)
- [ ] PRO-106 — "Assign SDR →": set the SDR on the selected prospects to any SDR, AE or admin (e.g. to split one account across SDRs by timezone) — pages/Contacts.tsx:3735, :1324 — assignmentsApi.bulkAssignContacts (admin)

### Touch loggers and comments (Prospects list)
- [ ] PRO-107 — Email logger: "Open Gmail compose" link, choose Sent / Replied / No response / Meeting booked (with hints; last logged outcome preselected), optional notes, "Log touch" — pages/Contacts.tsx:6196, :1849 — contactsApi.update (enrichment_data.manual_email {status, last_at, count}); activitiesApi.create (type email, event manual_email_logged)
- [ ] PRO-108 — An email log moves the sequence status: Meeting booked → meeting_booked; Replied → replied unless already booked or not interested; Sent/No response moves ready or research_needed to sent — pages/contacts/ProgressCell.tsx:117 — (client rule)
- [ ] PRO-109 — LinkedIn logger: "Open LinkedIn profile", choose Sent, In mail, Accepted, Follow-up, Meeting booked or Meeting rejected (with hints), optional notes, "Log touch" — pages/Contacts.tsx:6069, :1774 — contactsApi.update (linkedin_status, linkedin_last_at, derived sequence_status); activitiesApi.create (type linkedin, medium linkedin)
- [ ] PRO-110 — The LinkedIn logger shows the AI-generated LinkedIn message from the prospect's outreach sequence with a Copy button (suggested, never auto-filled) — pages/Contacts.tsx:6133, :1219 — outreachApi.getSequenceOptional (GET /api/v1/outreach/contacts/{id}/sequence)
- [ ] PRO-111 — WhatsApp logger: "Open WhatsApp chat" (wa.me with digits only), choose Message sent / Replied / No response / Meeting booked, notes, "Log message"; it writes a timeline activity only (no status change) — pages/Contacts.tsx:6287, :1926 — activitiesApi.create (type whatsapp, medium whatsapp)
- [ ] PRO-112 — Comments modal: add a comment (button or ⌘/Ctrl+Enter); previous comments listed newest first with author and time — pages/Contacts.tsx:6375, :1967, :1994 — activitiesApi.list (GET /api/v1/activities/?contact_id=&type=comment&limit=200); activitiesApi.create (type comment)
- [ ] PRO-113 — After a log or comment the list reloads silently and keeps the scroll position; a 2-second success toast confirms — pages/Contacts.tsx:1829, :849 — contactsApi.searchPaginated

### Call drawer (Prospects list, inline in `pages/Contacts.tsx`)
- [ ] PRO-114 — Open the call drawer from "Call", the number menu, or the mobile "Call prospect"; the list scroll position is remembered for when it closes — pages/Contacts.tsx:1530 — (client-only)
- [ ] PRO-115 — On open, dial through the Aircall widget (when Aircall is On) and push a "ring my phone" notification to the rep's registered mobile app; toasts report sent / not configured / not registered / not accepted / skipped — pages/Contacts.tsx:1460 — window.__aircallDial; pushApi.ringMobile (POST /api/v1/push/contacts/{id}/ring-mobile)
- [ ] PRO-116 — 10-second "recording starts" countdown with "Stop" and "Start now"; at zero the call recording starts by itself (only once the one-time recording notice has been acknowledged) — pages/Contacts.tsx:1498, :5363 — (client-only)
- [ ] PRO-117 — Switch to another of the prospect's numbers inside the drawer and re-dial without losing notes or the recording — pages/Contacts.tsx:5459, :1558 — window.__aircallDial; pushApi.ringMobile
- [ ] PRO-118 — Drawer header: "Call in progress"/"Ready to log", avatar, name, title, account chip, timezone chip with the prospect's local time, persona chip — pages/Contacts.tsx:5400 — (client-only)
- [ ] PRO-119 — Drawer quick actions: Email (Gmail compose), Task (Task Center, hand-off), LinkedIn profile, Log LinkedIn — pages/Contacts.tsx:5502 — (Log LinkedIn: owner/admin)
- [ ] PRO-120 — Pre-call intel in the drawer (see "Pre-call intel panel") — pages/Contacts.tsx:5550, :1190 — contactsApi.getPrecallBrief (GET /api/v1/contacts/{id}/precall-brief)
- [ ] PRO-121 — Call recording panel in the drawer (see "Call recording panel"); its AI suggestion pre-selects the disposition and fills the notes only if they are empty — pages/Contacts.tsx:5559 — callRecordingsApi
- [ ] PRO-122 — Notes with quick-insert chips: Send follow-up email, Booked meeting, Asked to call back later, Not the right person, Voicemail left (no callback yet) — pages/Contacts.tsx:5580 — (client-only)
- [ ] PRO-123 — Call outcome cards: Connected, Voicemail, Callback, No answer (default) — pages/Contacts.tsx:5305, :5616 — (client-only)
- [ ] PRO-124 — Disposition picker grouped Positive / Follow-up / Negative / No contact (11 options); choosing one suggests the outcome; Save stays disabled until one is chosen ("Pick a disposition to enable Save") — pages/Contacts.tsx:5311, :5656, :1587 — (client-only)
- [ ] PRO-125 — Follow-up date/time is required for "Interested/Follow-up Required" and "Call Back Later/Rescheduled" (pre-filled tomorrow 10:00 local); a reminder assigned to the caller is created on save — pages/Contacts.tsx:5793, :1700 — remindersApi.create (POST /api/v1/reminders/)
- [ ] PRO-126 — Recent activity list: calls saved in this session ("Just saved") plus recent activities from the pre-call brief; click one to expand — pages/Contacts.tsx:5814 — (client-only)
- [ ] PRO-127 — Save the call: first finish and upload any running recording (if that fails, stop with a toast; saving again logs the call without audio); then update the prospect (call status, disposition, notes, last-call time, next follow-up, derived sequence and prospect status), log a call activity carrying the recording id, create the reminder, toast, reload silently and refresh Calls today — pages/Contacts.tsx:1600 — contactsApi.update (PUT /api/v1/contacts/{id}); activitiesApi.create (POST /api/v1/activities/); remindersApi.create
- [ ] PRO-128 — Disposition rules: each disposition maps to a sequence status and a prospect status (e.g. Demo booked → Meeting Booked, Call back later → Reach Out Later, Wrong number or DNC → DND); Meeting Booked is never downgraded; Not interested and DND move only to Meeting Booked — lib/prospectWorkflow.ts:15, :147, :159 — (client rule)
- [ ] PRO-129 — When the derived prospect status is Meeting Booked or Meeting Done, the account's status is set to match (best effort) — pages/Contacts.tsx:1660; lib/contactStatusSync.ts:4 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id})
- [ ] PRO-130 — "Save & next" saves and opens the next prospect on the page that has a phone (power dialing); "Skip" / "Skip (don't save)" moves there without saving, or closes when there is none — pages/Contacts.tsx:6037, :1755, :2133 — (client-only)
- [ ] PRO-131 — Closing is blocked (with a toast) while recording or uploading; Escape closes; focus stays inside the drawer; a pending countdown is cancelled on close — pages/Contacts.tsx:1764, :1569 — (client-only)

### Call recording panel (`pages/contacts/CallRecordingPanel.tsx`; also inside CallDispositionDrawer and the deal call logger)
- [ ] PRO-132 — One-time recording notice per browser ("Tell the person you're calling…"); "I understand — start recording" acknowledges it and starts; uploads carry the acknowledgement time; the drawers' auto-start is blocked until it is acknowledged — pages/contacts/CallRecordingPanel.tsx:675; pages/contacts/callRecordingConsent.ts:11 — (client-only: localStorage `crm.callRecording.consentAcknowledgedAt`, in-memory fallback)
- [ ] PRO-133 — Record the laptop microphone in the browser (webm/opus) with a live timer and level meter; microphone-permission errors are shown — pages/contacts/CallRecordingPanel.tsx:661, :236 — (client-only)
- [ ] PRO-134 — Pause and resume the recording (paused time is left out of the duration) — pages/contacts/CallRecordingPanel.tsx:768 — (client-only)
- [ ] PRO-135 — "Stop & save" uploads the audio with its duration, linked to the prospect (or the deal) — pages/contacts/CallRecordingPanel.tsx:780, :392 — callRecordingsApi.upload (POST /api/v1/calls/recordings/, multipart)
- [ ] PRO-136 — If no voice is heard in the first ~25 s, ask "did the prospect pick up?" with "End call (no answer)" (discards the audio) or "Keep going" — pages/contacts/CallRecordingPanel.tsx:794 — (client-only)
- [ ] PRO-137 — Processing status: Uploading audio…, Transcribing with Whisper…, Classifying disposition with Claude…; polled every 3 s — pages/contacts/CallRecordingPanel.tsx:822, :458 — callRecordingsApi.get (GET /api/v1/calls/recordings/{id})
- [ ] PRO-138 — Result: AI disposition with confidence and summary ("Pre-filled below — you can change it before saving"), or a note that no confident disposition came back — pages/contacts/CallRecordingPanel.tsx:836 — (recording row)
- [ ] PRO-139 — Read the transcript and correct it inline (Edit, Save, Cancel) — pages/contacts/CallRecordingPanel.tsx:864, :514 — callRecordingsApi.patch (PATCH /api/v1/calls/recordings/{id})
- [ ] PRO-140 — Retry transcription after a failure (re-uses the buffered audio for about 30 minutes; expired audio returns 410) — pages/contacts/CallRecordingPanel.tsx:725, :492 — callRecordingsApi.retry (POST /api/v1/calls/recordings/{id}/retry)
- [ ] PRO-141 — "Record again" / "Start a new recording" on the same prospect — pages/contacts/CallRecordingPanel.tsx:949 — (client-only)
- [ ] PRO-142 — Prior recordings strip (last 10): status, AI disposition, summary or failure reason, show/hide transcript, and delete after a confirm (kept in the audit log) — pages/contacts/CallRecordingPanel.tsx:557, :443 — callRecordingsApi.listForContact (GET /api/v1/calls/recordings/?contact_id=&limit=10) or listForDeal (?deal_id=); callRecordingsApi.delete (DELETE /api/v1/calls/recordings/{id})
- [ ] PRO-143 — Results that arrive after the rep moved to another prospect are dropped, so a recording or AI suggestion never lands on the wrong prospect — pages/contacts/CallRecordingPanel.tsx:145 — (client-only)

### Pre-call intel panel (`pages/contacts/PreCallIntelPanel.tsx`; also inside CallDispositionDrawer)
- [ ] PRO-144 — Identity strip: title · company · industry, phone, outreach-lane and sequence-status chips — pages/contacts/PreCallIntelPanel.tsx:52 — contactsApi.getPrecallBrief (GET /api/v1/contacts/{id}/precall-brief)
- [ ] PRO-145 — Last email sent: subject, how long ago, Opened/Clicked badges, snippet — pages/contacts/PreCallIntelPanel.tsx:82 — contactsApi.getPrecallBrief
- [ ] PRO-146 — Recent signals with type-coloured dots (funding, jobs, PR, news, review, LinkedIn) and "open" links — pages/contacts/PreCallIntelPanel.tsx:109 — contactsApi.getPrecallBrief
- [ ] PRO-147 — Conversation starter and personalization notes from account sourcing — pages/contacts/PreCallIntelPanel.tsx:134 — contactsApi.getPrecallBrief
- [ ] PRO-148 — Up to 4 talking points, a collapsed "Objection handles (N)" playbook, and an empty state when there is no brief — pages/contacts/PreCallIntelPanel.tsx:153, :166, :184 — contactsApi.getPrecallBrief

### Progress cell (`pages/contacts/ProgressCell.tsx`; also used by LogEmailDialog and the notification bell)
- [ ] PRO-149 — Email, Call and LinkedIn chips coloured grey (not started), amber (in flight), green (positive), red (negative), each with a full-detail tooltip — pages/contacts/ProgressCell.tsx:383 — (client-only)
- [ ] PRO-150 — Email lane: Not sent, Sent, Sent (manual), Opened (N opens), Positive reply, Meeting booked, Negative reply, Bounced; it only claims "sent" with evidence (tracked opens/clicks, an Instantly status past "queued", or a rep's log) — pages/contacts/ProgressCell.tsx:131 — (client rule)
- [ ] PRO-151 — Call lane: Not called, N attempts, Interested · follow-up / Callback scheduled with the date, Demo booked / Meeting confirmed, Not interested / Gatekeeper / Poor fit, Wrong number / Do not contact — pages/contacts/ProgressCell.tsx:212 — (client rule)
- [ ] PRO-152 — LinkedIn lane appears once a motion exists: Request sent, In mail, Accepted, Follow-up, Meeting booked, Meeting rejected — pages/contacts/ProgressCell.tsx:285 — (client rule)
- [ ] PRO-153 — Meta line: "Last touch X", "Seq done/total", "D<days since launch>" and "N late", fetched for the whole page in one batch call — pages/contacts/ProgressCell.tsx:413; pages/Contacts.tsx:1128 — contactsApi.getLifecycleSummaries (POST /api/v1/contacts/sequence-lifecycle/summaries)

### Add Prospect modal (`pages/contacts/AddProspectModal.tsx`; also opened from Pipeline)
- [ ] PRO-154 — Fields: first name, last name, email, phone, extra numbers (number + label rows, add/remove), title, company (required, searchable), LinkedIn URL — pages/contacts/AddProspectModal.tsx:163 — contactsApi.create (POST /api/v1/contacts/)
- [ ] PRO-155 — Validation: first or last name required; the prospect must be mapped to an existing company; errors show inline and as a toast — pages/contacts/AddProspectModal.tsx:85, :93, :143 — (client-only)
- [ ] PRO-156 — Success toast "<name> added to Prospecting" and list reload; the modal can't be closed while saving — pages/contacts/AddProspectModal.tsx:138, :69 — (client-only)

### Convert to deal (Prospects list)
- [ ] PRO-157 — If a deal named "<Account> - <Prospect>" already exists on the account, link the prospect to it as Champion and open it (info toast) instead of creating a duplicate — pages/Contacts.tsx:1413 — dealsApi.list (GET /api/v1/deals/?company_id=); dealsApi.addContact (POST /api/v1/deals/{id}/contacts)
- [ ] PRO-158 — Otherwise open the Pipeline "New deal" modal pre-filled (name, account, owner = the prospect's AE, stage Qualified lead) for review; on create, link the prospect as Champion and go to `/pipeline` — pages/Contacts.tsx:4881, :1437 — CreateDealModal (hand-off) → dealsApi.create; dealsApi.addContact
- [ ] PRO-159 — Converting a prospect with no account is refused with "Company required" — pages/Contacts.tsx:1414 — (client-only)

### Marketing Inbound variant (`/marketing-inbound/prospects`)
- [ ] PRO-160 — The list, KPI stats, "Assign all" and uploads only cover marketing leads (`origin=marketing` is added automatically under /marketing-inbound) — lib/api/core.ts:107; lib/api/crm.ts:302 — withLeadOrigin on GET /api/v1/contacts/, /contacts/stats, PATCH /assignments/contacts/by-filter, POST /contacts/import-csv
- [ ] PRO-161 — Template, Upload Prospects and Add Prospect are hidden for non-admins — pages/Contacts.tsx:283 — (admin)
- [ ] PRO-162 — The upload template gains a "Channel" column with a sample value — pages/Contacts.tsx:897 — (client-only)
- [ ] PRO-163 — Add Prospect requires first and last name and a Channel (MarketingChannelSelect, MKT-019; Events needs an event) — pages/contacts/AddProspectModal.tsx:76, :174 — contactsApi.create (marketing_channel; server: admin)
- [ ] PRO-164 — "Account not in the CRM? Add it now": enter account name and website (must contain a dot); the account is created in Marketing Inbound, enrichment starts, and the prospect is added to it; "Pick an existing company instead" goes back — pages/contacts/AddProspectModal.tsx:230, :105 — marketingApi.addProspectWithAccount (POST /api/v1/marketing/prospects/with-account) (server: admin)
- [ ] PRO-165 — Additional notes field: saved as the prospect's first note and shown in the Comments column — pages/contacts/AddProspectModal.tsx:273 — contactsApi.create (additional_notes)
- [ ] PRO-166 — Saved filters are kept separately (`crm.prospecting.filters.marketing`); the table column layout is shared with Prospecting — lib/filterStorage.ts:5 — (client-only)

### Mobile layout (≤1080 px)
- [ ] PRO-167 — A card list replaces the KPI tiles, toolbar, quick views, filter panel, table and board; the header shows total, calls today and "Shared view; edit your assigned prospects"; no upload, export, template or Add buttons on this view — pages/Contacts.tsx:2669, :2151 — (mobile)
- [ ] PRO-168 — "My list" / "All reps" toggle — pages/Contacts.tsx:2699 — owner_id= (mobile)
- [ ] PRO-169 — Search any name, email, company or phone — pages/Contacts.tsx:2719 — q= (mobile)
- [ ] PRO-170 — Outcome chips: All outcomes, Unreviewed, Demo Scheduled/Booked, Interested/Follow-up Required, Meeting Confirmed — pages/Contacts.tsx:2729 — call_disposition= (mobile)
- [ ] PRO-171 — Selection panel (SDRs, or once something is selected): Select page/Clear, Delete selected, Add follow-up; SDRs also get "Select company on page" and "Claim SDR" — pages/Contacts.tsx:2771 — (mobile)
- [ ] PRO-172 — Prospect cards: checkbox, name, company link with account badges, title, phone, last call outcome, a large "Call prospect" button, Email, LinkedIn and Details — pages/Contacts.tsx:2846 — (mobile)
- [ ] PRO-173 — Previous / Next paging with "Page X / Y" — pages/Contacts.tsx:2964 — (mobile)
- [ ] PRO-174 — The call drawer becomes full-screen at ≤1080 px and the bottom nav hides while it is open — index.css:1821, :2495 — (mobile)

### Shared pickers and filter controls
- [ ] PRO-175 — AssignDropdown: assign or unassign the AE or SDR slot on a prospect or account; offers active AE, SDR, admin and agency users with the matching role listed first; "Unassign"; people who can't assign see the name or "Unassigned" read-only — components/AssignDropdown.tsx:41, :50, :173 — assignmentsApi.assignContact / assignCompany (PATCH /api/v1/assignments/contact/{id} | company/{id})
- [ ] PRO-176 — Who may assign through AssignDropdown: admins on any record; AEs and SDRs on prospects only (account slots are admin-only); a caller can also force read-only; a failed assignment shows no message — components/AssignDropdown.tsx:67, :82 — (admin; AE/SDR on prospects)
- [ ] PRO-177 — SearchableCompanySelect: type at least 2 characters to search CRM companies and Account Sourcing companies together (250 ms debounce, 50 of each, merged); optional "none" entry; the selected company is loaded by id (also under PIP) — components/SearchableCompanySelect.tsx:72, :43, :230 — companiesApi.search (GET /api/v1/companies/?q=); accountSourcingApi.listCompaniesPaginated (GET /api/v1/account-sourcing/companies?q=); companiesApi.get (GET /api/v1/companies/{id})
- [ ] PRO-178 — MultiSelectFilter: checkbox list with a search box, an "All…" option, Clear, and close on Escape or an outside click (Prospects, Account Sourcing, Pipeline; also under PIP) — components/filters/MultiSelectFilter.tsx:6 — (client-only)
- [ ] PRO-179 — RangeFilter: min/max number popover with presets and Clear; the label reads e.g. "≥ 3 calls" or "2–5 calls" — components/filters/RangeFilter.tsx:9 — (client-only)
- [ ] PRO-180 — DateRangeFilter: From/To date popover with caller-supplied presets and Clear; the label reads "From …", "Until …" or a range — components/filters/DateRangeFilter.tsx:20 — (client-only)
- [ ] PRO-181 — ViewModeToggle: Board / Table segmented control (Prospects and Pipeline; also under PIP) — components/ViewModeToggle.tsx:5 — (client-only)
- [ ] PRO-182 — PagedCards: pages long board columns 12 cards at a time with Previous/Next and "a–b of N" (used by the Pipeline board; also under PIP) — components/PagedCards.tsx:4 — (client-only)

## Prospect detail (`/contacts/:id`, `/account-sourcing/contacts/:id`)

### Routing and load
- [ ] PDT-001 — Open a prospect at `/contacts/:id`: the page loads the contact, its account and any legacy outreach sequence, then shows the full prospect workspace if the prospect is "sourced" (has an account, a sourcing batch, an uploaded raw row or sequence plan, an outreach lane, a sequence or Instantly status, or a warm-intro path) and the legacy contact layout otherwise — pages/ContactDetail.tsx:143 — contactsApi.get (GET /api/v1/contacts/{id}); companiesApi.get (GET /api/v1/companies/{id}); outreachApi.getSequenceOptional (GET /api/v1/outreach/contacts/{id}/sequence)
- [ ] PDT-002 — Open the same prospect workspace at `/account-sourcing/contacts/:id` (linked from account-detail stakeholder rows and task links); it loads through the account-sourcing endpoints and falls back to the generic ones — pages/AccountSourcingContactDetail.tsx:148 — accountSourcingApi.getContact (GET /api/v1/account-sourcing/contacts/{id}) → contactsApi.get; accountSourcingApi.getCompany (GET /api/v1/account-sourcing/companies/{id}) → companiesApi.get

### Prospect workspace: header (`pages/AccountSourcingContactDetail.tsx`)
- [ ] PDT-003 — Go back (browser history) — pages/AccountSourcingContactDetail.tsx:602 — (client-only)
- [ ] PDT-004 — Jump to the parent account (`/account-sourcing/:companyId`) from the header link — pages/AccountSourcingContactDetail.tsx:606 — (client-only)
- [ ] PDT-005 — See record provenance chips: source, added by, added on, updated (hidden on phones) — pages/AccountSourcingContactDetail.tsx:622 — (client-only)
- [ ] PDT-006 — See a "View only" notice, with every edit control disabled, when you are not the prospect's assigned AE or SDR and not an admin — pages/AccountSourcingContactDetail.tsx:629 — (owner/admin)
- [ ] PDT-007 — Set the prospect's manual status on a 9-pill bar (Cold, In Progress, Meeting Booked, Meeting Done, In Pipeline, Not the Right Prospect, DND, Reach Out Later, Not interested); clicking the active pill clears it; the change is optimistic, rolls back on failure and shows an "Update failed" toast — pages/AccountSourcingContactDetail.tsx:122; components/ContactStatusBar.tsx:76 — accountSourcingApi.updateContact (PUT /api/v1/account-sourcing/contacts/{id}) (owner/admin)
- [ ] PDT-008 — Give a reason (at least 5 characters) in a popup when moving to Not the Right Prospect, Reach Out Later or DND; the latest reason shows under the bar and is saved to the timeline — components/ContactStatusBar.tsx:20, :149 — accountSourcingApi.updateContact (account_status_reason) (owner/admin)
- [ ] PDT-009 — Setting Meeting Booked or Meeting Done on a prospect also sets the parent account's status (last write wins) — lib/contactStatusSync.ts:4, :14 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id})
- [ ] PDT-010 — Tag the prospect with events (EventTagEditor, MKT-026) — pages/AccountSourcingContactDetail.tsx:638 — eventsApi.tag (POST /api/v1/events/tag) (owner/admin)
- [ ] PDT-011 — See the "Automated progress" box: momentum score and summary, coloured by tracking label (hidden on phones) — pages/AccountSourcingContactDetail.tsx:646 — (client-only)
- [ ] PDT-012 — Enrich an attached account that is unresearched (never enriched, or a `.unknown` domain) from the "Company enrichment" banner; an alert confirms it was queued (hidden on phones) — pages/AccountSourcingContactDetail.tsx:667, :285 — accountSourcingApi.reEnrichCompany (POST /api/v1/account-sourcing/companies/{id}/re-enrich) (owner/admin)
- [ ] PDT-013 — "Add & enrich company" when the prospect has no account but its uploaded row names one: creates the account in Account Sourcing (name and domain from the raw row), maps the prospect to it and queues enrichment — pages/AccountSourcingContactDetail.tsx:293 — accountSourcingApi.createManualCompany (POST /api/v1/account-sourcing/companies/manual); contactsApi.update (PUT /api/v1/contacts/{id}) (owner/admin)
- [ ] PDT-014 — Email the prospect through a Gmail compose link — pages/AccountSourcingContactDetail.tsx:741 — (client-only)
- [ ] PDT-015 — Add, edit or clear the prospect's email inline (Enter saves, Escape cancels) — pages/AccountSourcingContactDetail.tsx:721, :329 — contactsApi.update (PUT /api/v1/contacts/{id}) (owner/admin)
- [ ] PDT-016 — See and copy the account's Zippy ID (`zippy+<alias>@beacon.li`) to CC on client threads so the email is attributed to the account — pages/AccountSourcingContactDetail.tsx:755 — (client-only)
- [ ] PDT-017 — "Call <phone>" opens the call disposition drawer; disabled with a tooltip for users who may not log calls — pages/AccountSourcingContactDetail.tsx:807 — (AE/SDR/admin or owner)
- [ ] PDT-018 — Add, edit or clear the primary phone inline — pages/AccountSourcingContactDetail.tsx:788, :342 — contactsApi.update (PUT /api/v1/contacts/{id}) (owner/admin)
- [ ] PDT-019 — Open the prospect's LinkedIn profile (unsafe URLs render as plain text) — pages/AccountSourcingContactDetail.tsx:831 — (client-only)
- [ ] PDT-020 — "Tasks" opens the Task Center for this prospect — pages/AccountSourcingContactDetail.tsx:837, :939, :1663 — TaskCenterModal (hand-off)
- [ ] PDT-021 — Log a LinkedIn touch from the header; needs a saved LinkedIn URL, and a tooltip explains when it is disabled — pages/AccountSourcingContactDetail.tsx:843 — opens LogLinkedInDialog (owner/admin)
- [ ] PDT-022 — "Convert to Deal" (shown only when the prospect has an account and a meeting is booked per sequence status, Instantly status or tracking stage/summary): creates a deal in the "deal" pipeline at Demo Done named "<Account> - <Prospect>", owned by the prospect's AE, geography mapped from the account region (US, Americas, India, APAC, Rest of World), tagged converted_from_prospect with a default next step; then adds the prospect as Champion and opens `/pipeline?deal=<id>` — pages/AccountSourcingContactDetail.tsx:243, :254, :945 — dealsApi.create (POST /api/v1/deals/); dealsApi.addContact (POST /api/v1/deals/{id}/contacts) (owner/admin)
- [ ] PDT-023 — Re-enrich the prospect; shows "Queued — enrichment running in background" or "Failed — try again" inline for 4 s (no progress polling) — pages/AccountSourcingContactDetail.tsx:957 — accountSourcingApi.reEnrichContact (POST /api/v1/account-sourcing/contacts/{id}/re-enrich) (owner/admin)
- [ ] PDT-024 — Toggle the "Engagement (N)" panel — pages/AccountSourcingContactDetail.tsx:985 — activitiesApi.list (GET /api/v1/activities/?contact_id=)
- [ ] PDT-025 — On phones (≤760 px): Call becomes a full-width primary button; provenance, progress, the enrichment banner and the desktop action row are hidden (so Convert to Deal, Re-enrich and the Engagement toggle are unavailable); the sidebar stops being sticky — pages/AccountSourcingContactDetail.tsx:457; pages/prospect-detail-refresh.css:288 — (mobile)
- [ ] PDT-026 — On phones, a "Contact info" card offers inline email and phone edit, tap-to-call, and an "account · time zone" line — pages/AccountSourcingContactDetail.tsx:855 — contactsApi.update (mobile)

### Prospect workspace: metric cards
- [ ] PDT-027 — Five metric cards: Auto Stage; Momentum; Outreach Lane (the prospect's lane, or the account's recommended lane); Warm Path (strength, account path or Direct); Account Priority (band and score, with interest, committee and leverage) — pages/AccountSourcingContactDetail.tsx:995 — (client-only)
- [ ] PDT-028 — Account Priority is computed in the browser: 52% ICP + 20% inferred intent + 13% committee coverage + 10% interest + 5% warm-path leverage, with disposition and outreach-status overrides; bands are high ≥75, medium ≥50 — lib/utils.ts:191 — (client rule)

### Prospect workspace: main column
- [ ] PDT-029 — Launch, edit and configure this prospect's outreach inline ("Prospect Outreach", OutreachDrawer in inline mode, SEQ-069); its call action opens the call drawer — pages/AccountSourcingContactDetail.tsx:1061 — OutreachDrawer (hand-off to SEQ)
- [ ] PDT-030 — Enroll the prospect in a sequence (AddToSequenceButton, SEQ-017 to SEQ-020) — pages/AccountSourcingContactDetail.tsx:1065 — sequencesApi (owner/admin)
- [ ] PDT-031 — Automation signal cards: email signal (sequence or Instantly status), call signal ("Aircall ready" or "Phone missing") and last signal date — pages/AccountSourcingContactDetail.tsx:1069 — (client-only)
- [ ] PDT-032 — Engagement timeline: the newest 15 synced activities, each with a source badge (Instantly, Aircall, Beacon), medium, email subject, content cut at 200 characters, AI summary and call outcome — pages/AccountSourcingContactDetail.tsx:1108 — activitiesApi.list (GET /api/v1/activities/?contact_id=)
- [ ] PDT-033 — Add a note with Save or ⌘/Ctrl+Enter; a "Note not saved" toast on failure — pages/AccountSourcingContactDetail.tsx:1179 — accountSourcingApi.addContactNote (POST /api/v1/account-sourcing/contacts/{id}/notes) (owner/admin)
- [ ] PDT-034 — Read the notes log, newest first, with author ("Note by …" or "By system") and time — pages/AccountSourcingContactDetail.tsx:1242 — (client-only)
- [ ] PDT-035 — Read the Sales Playbook: Hooks To Use, Conversation Starter, Talking Points, Pain Points and Prospecting Priorities (from the sequence plan, AI summary and account profile) — pages/AccountSourcingContactDetail.tsx:1256 — (client-only)
- [ ] PDT-036 — Read every column of the uploaded prospect row ("Uploaded Prospect Intelligence"), falling back to the account's import row — pages/AccountSourcingContactDetail.tsx:1282 — (client-only)

### Prospect workspace: sidebar
- [ ] PDT-037 — On desktop the sidebar is sticky and scrolls on its own; it widens at ≥1600 px — pages/prospect-detail-refresh.css:155, :342 — (client-only)
- [ ] PDT-038 — Edit name and details in the Prospect Snapshot: first name (required), last name, title, time zone (canonical list; an unknown stored value is kept); only changed fields are sent; changing the title re-runs persona classification; Enter saves, Escape cancels; "Add title" shortcut — pages/AccountSourcingContactDetail.tsx:1299, :404 — contactsApi.update (PUT /api/v1/contacts/{id}) (owner/admin)
- [ ] PDT-039 — Email row: compose in Gmail, or edit/add the email — pages/AccountSourcingContactDetail.tsx:1386 — contactsApi.update (owner/admin)
- [ ] PDT-040 — Phone row: open the call drawer, or edit/add the phone — pages/AccountSourcingContactDetail.tsx:1422 — contactsApi.update (owner/admin)
- [ ] PDT-041 — Manage extra phone numbers ("More Phones"): add or remove rows with a number and a label (mobile/office); blank numbers are dropped — pages/AccountSourcingContactDetail.tsx:1463, :438 — contactsApi.update (additional_phones) (owner/admin)
- [ ] PDT-042 — Click a saved extra number to dial it in the Aircall widget — pages/AccountSourcingContactDetail.tsx:1513 — window.__aircallDial (client-only)
- [ ] PDT-043 — Add, edit or clear the LinkedIn URL; it must be a linkedin.com address, https:// is added automatically, and an alert shows when it is invalid — pages/AccountSourcingContactDetail.tsx:1535, :355 — contactsApi.update (owner/admin)
- [ ] PDT-044 — Assign the prospect's AE; the account's owner shows as a fallback (AssignDropdown, PRO-175) — pages/AccountSourcingContactDetail.tsx:1577 — assignmentsApi.assignContact (PATCH /api/v1/assignments/contact/{id}) (owner/admin)
- [ ] PDT-045 — Assign the prospect's SDR (AssignDropdown) — pages/AccountSourcingContactDetail.tsx:1591 — assignmentsApi.assignContact (owner/admin)
- [ ] PDT-046 — See Sequence Status, Instantly Status, Persona, Enriched date and Updated date — pages/AccountSourcingContactDetail.tsx:1604 — (client-only)
- [ ] PDT-047 — See account context: account link, Account Thesis, Why Now, Beacon Angle, Recommended Strategy, Next Best Action and Uploaded Fit Type (or "not attached to a sourced company") — pages/AccountSourcingContactDetail.tsx:1611 — (client-only)
- [ ] PDT-048 — Edit the parent account's domain from the prospect page; http(s):// and a trailing slash are stripped; placeholder domains show greyed — pages/AccountSourcingContactDetail.tsx:1615, :309 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id}) (owner/admin of the prospect)

### Legacy contact layout (`pages/ContactDetail.tsx`, unsourced contacts only)
- [ ] PDT-049 — Go back — pages/ContactDetail.tsx:164 — (client-only)
- [ ] PDT-050 — See name, title and the tracking stage, score and summary box — pages/ContactDetail.tsx:176, :199 — (client-only)
- [ ] PDT-051 — Tag the contact with events (EventTagEditor) — pages/ContactDetail.tsx:179 — eventsApi.tag (POST /api/v1/events/tag) (owner/admin)
- [ ] PDT-052 — Jump to the account (`/account-sourcing/:id`) and see the email — pages/ContactDetail.tsx:211 — (client-only)
- [ ] PDT-053 — Click the phone to dial it in the Aircall widget — pages/ContactDetail.tsx:220 — window.__aircallDial (client-only)
- [ ] PDT-054 — Open the LinkedIn profile — pages/ContactDetail.tsx:229 — (client-only)
- [ ] PDT-055 — Log a LinkedIn touch from the header link or the Timeline button — pages/ContactDetail.tsx:234, :398 — opens LogLinkedInDialog (owner/admin)
- [ ] PDT-056 — Edit the time zone as free text (an IANA name; blank clears it) — pages/ContactDetail.tsx:242, :105 — contactsApi.update (PUT /api/v1/contacts/{id}) (owner/admin)
- [ ] PDT-057 — Manage extra phone numbers with labels — pages/ContactDetail.tsx:264, :117 — contactsApi.update (additional_phones) (owner/admin)
- [ ] PDT-058 — Click an extra number to dial it in the Aircall widget — pages/ContactDetail.tsx:313 — window.__aircallDial (client-only)
- [ ] PDT-059 — "Generate Brief": AI stakeholder brief — pages/ContactDetail.tsx:344, :80 — contactsApi.getBrief (GET /api/v1/contacts/{id}/brief)
- [ ] PDT-060 — Enroll in a sequence (AddToSequenceButton) — pages/ContactDetail.tsx:365 — sequencesApi (owner/admin)
- [ ] PDT-061 — Generate a legacy AI outreach sequence, which then opens the outreach drawer; shows its status, persona and first subject — pages/ContactDetail.tsx:371, :93 — outreachApi.generate (POST /api/v1/outreach/generate/{contactId}) (owner/admin)
- [ ] PDT-062 — "Open Sequence" opens the existing legacy sequence in the outreach drawer — pages/ContactDetail.tsx:374, :408 — OutreachDrawer (hand-off to SEQ) (owner/admin)
- [ ] PDT-063 — See the unified contact timeline (UnifiedTimeline, PDT-090) — pages/ContactDetail.tsx:404 — timelineApi.forContact (GET /api/v1/contacts/{id}/timeline)

### Call disposition drawer (`pages/contacts/CallDispositionDrawer.tsx`; used on detail pages and Tasks)
- [ ] PDT-064 — Open the drawer from the prospect workspace Call buttons (hero, snapshot, mobile card, inline outreach), account-detail stakeholder rows (pages/AccountSourcingCompanyDetail.tsx:347) and the Tasks cadence "Log call" step (components/CadenceStepAction.tsx:97) — pages/contacts/CallDispositionDrawer.tsx:62 — (client-only)
- [ ] PDT-065 — On open, auto-dial the prospect in the Aircall widget when Aircall is On in this browser — pages/contacts/CallDispositionDrawer.tsx:94, :115 — window.__aircallDial (client-only)
- [ ] PDT-066 — On open, ring the rep's phone with a push to their registered mobile app; toasts report sent, not configured, not registered, not accepted or skipped — pages/contacts/CallDispositionDrawer.tsx:120 — pushApi.ringMobile (POST /api/v1/push/contacts/{id}/ring-mobile)
- [ ] PDT-067 — A 10-second "Recording starts in Ns…" countdown with Stop and Start now, after which call recording starts by itself; only after the one-time recording notice was acknowledged — pages/contacts/CallDispositionDrawer.tsx:142, :395 — (client-only) → CallRecordingPanel
- [ ] PDT-068 — Drawer header: "Call in progress" or "Ready to log", account chip, time-zone chip with the prospect's live local time, persona chip and phone — pages/contacts/CallDispositionDrawer.tsx:443, :474 — (client-only)
- [ ] PDT-069 — Close with ×, the backdrop or Escape (focus trapped inside); closing is blocked, with a toast, while recording or uploading — pages/contacts/CallDispositionDrawer.tsx:98, :106 — (client-only)
- [ ] PDT-070 — "Task" opens the Task Center from the drawer — pages/contacts/CallDispositionDrawer.tsx:497 — TaskCenterModal (hand-off)
- [ ] PDT-071 — Email the prospect from the drawer (Gmail compose) — pages/contacts/CallDispositionDrawer.tsx:509 — (client-only)
- [ ] PDT-072 — Open the prospect's LinkedIn profile from the drawer — pages/contacts/CallDispositionDrawer.tsx:519 — (client-only)
- [ ] PDT-073 — Log a LinkedIn touch from the drawer (needs a LinkedIn URL) — pages/contacts/CallDispositionDrawer.tsx:534 — opens LogLinkedInDialog
- [ ] PDT-074 — Pre-call intel for the prospect (PreCallIntelPanel, PRO-144 to PRO-148) — pages/contacts/CallDispositionDrawer.tsx:552, :316 — contactsApi.getPrecallBrief (GET /api/v1/contacts/{id}/precall-brief)
- [ ] PDT-075 — Record the call (CallRecordingPanel, PRO-132 to PRO-143); the AI suggestion pre-selects a disposition and fills the notes if they are empty — pages/contacts/CallDispositionDrawer.tsx:557, :563 — callRecordingsApi
- [ ] PDT-076 — Call notes with quick-insert chips: Send follow-up email, Booked meeting, Asked to call back later, Not the right person, Voicemail left — pages/contacts/CallDispositionDrawer.tsx:573, :593 — (client-only)
- [ ] PDT-077 — Pick the call outcome: Connected, Voicemail, Callback or No answer (default) — pages/contacts/CallDispositionDrawer.tsx:343, :604 — (client-only)
- [ ] PDT-078 — Pick the required disposition from a grouped list (Positive, Follow-up, Negative, No contact); picking one suggests the outcome; Save stays disabled until one is chosen — pages/contacts/CallDispositionDrawer.tsx:349, :644, :768 — (client-only)
- [ ] PDT-079 — For "Interested/Follow-up Required" and "Call Back Later", set a required follow-up date and time (default tomorrow 10:00 local); a reminder is created on save — pages/contacts/CallDispositionDrawer.tsx:772, :266 — remindersApi.create (POST /api/v1/reminders/)
- [ ] PDT-080 — Recent activity: calls saved in this session ("Just saved") plus recent activities from the pre-call brief; click one to expand — pages/contacts/CallDispositionDrawer.tsx:846 — (client-only)
- [ ] PDT-081 — "Save: <disposition>": first finish and upload any running recording (if the upload fails the save stops; saving again logs without audio); then write call status, disposition, notes, last-call time, next follow-up and the derived statuses; on error the drawer stays open with a "Save failed" toast — pages/contacts/CallDispositionDrawer.tsx:180, :214 — contactsApi.update (PUT /api/v1/contacts/{id})
- [ ] PDT-082 — Disposition-to-status rules: sequence status derived as interested, meeting_booked or not_interested; prospect status derived (Demo booked → Meeting Booked, No answer → Reach Out Later, Wrong number or DNC → DND, Poor fit → Not the Right Prospect); Meeting Booked never downgraded; Not interested or DND only move to Meeting Booked — lib/prospectWorkflow.ts:15, :147, :159 — (client rule)
- [ ] PDT-083 — When the derived prospect status is Meeting Booked or Meeting Done, also update the account's status (best effort) — pages/contacts/CallDispositionDrawer.tsx:229 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id})
- [ ] PDT-084 — Log a manual "call" activity with the disposition, outcome, follow-up time and recording id — pages/contacts/CallDispositionDrawer.tsx:243 — activitiesApi.create (POST /api/v1/activities/)
- [ ] PDT-085 — When opened from a cadence task, saving the call also advances that sequence step — pages/contacts/CallDispositionDrawer.tsx:226 — contactsApi.update (cadence_task_id)
- [ ] PDT-086 — "Skip" / "Skip (don't save)" closes without logging; blocked while recording — pages/contacts/CallDispositionDrawer.tsx:302, :986 — (client-only)
- [ ] PDT-087 — On tablets and phones (≤1080 px) the drawer takes the full screen with its own scroll and a sticky Save bar; the mobile bottom nav hides while it is open — index.css:1821, :2495 — (mobile)

### ContactStatusBar (`components/ContactStatusBar.tsx`; also on account-detail stakeholder rows)
- [ ] PDT-088 — Compact status bar on account-detail stakeholder rows; clicking it doesn't open the row — components/ContactStatusBar.tsx:23; pages/AccountSourcingCompanyDetail.tsx:273 — accountSourcingApi.updateContact (PUT /api/v1/account-sourcing/contacts/{id})

### ProvenanceBar (`components/ProvenanceBar.tsx`; also on account detail and the deal drawer)
- [ ] PDT-089 — Provenance chips: Source with friendly names (Manually added, CSV / Excel upload, ClickUp migration, Gmail sync, Account sourcing, Apollo or Hunter enrichment, Manual entry), By, Added, Enriched and Updated (hidden when equal to Added); nothing renders without data — components/ProvenanceBar.tsx:22, :53 — (client-only)

### UnifiedTimeline (`components/UnifiedTimeline.tsx`; also on company detail and the deal drawer)
- [ ] PDT-090 — Unified activity timeline for a contact (last 100), a company, or a deal (last 150) — components/UnifiedTimeline.tsx:63 — timelineApi.forContact (GET /api/v1/contacts/{id}/timeline); timelineApi.forCompany (GET /api/v1/companies/{id}/timeline); timelineApi.forDeal (GET /api/v1/deals/{id}/timeline)
- [ ] PDT-091 — Filter the timeline by All, Email, Calls, LinkedIn, WhatsApp, Meetings (including transcripts), Notes (notes, comments, import notes) or System (field and stage changes, deal created, contact linked) — components/UnifiedTimeline.tsx:19 — (client-only)
- [ ] PDT-092 — Refresh the timeline — components/UnifiedTimeline.tsx:128 — same calls as PDT-090
- [ ] PDT-093 — Each entry shows a kind icon, title and subtitle (using configured stage labels), "Logged by <rep>", and Recording or Meeting link buttons when present — components/UnifiedTimeline.tsx:150, :181, :191 — (client-only)

### LogLinkedInDialog (`components/LogLinkedInDialog.tsx`; prospect pages, call drawer, account stakeholders, Tasks cadence steps)
- [ ] PDT-094 — Log a LinkedIn touch: pick Sent, In mail, Accepted, Follow-up, Meeting booked or Meeting rejected (hint for each; the current status preselected), optional notes; errors show inline — components/LogLinkedInDialog.tsx:12, :127 — contactsApi.update (PUT /api/v1/contacts/{id}: linkedin_status, linkedin_last_at)
- [ ] PDT-095 — Open the LinkedIn profile from the dialog — components/LogLinkedInDialog.tsx:122 — (client-only)
- [ ] PDT-096 — A LinkedIn outcome moves the sequence status: Meeting booked → meeting_booked; Meeting rejected → not_interested; Follow-up → replied; Sent, In mail and Accepted leave it; Meeting Booked never downgraded — lib/prospectWorkflow.ts:176 — (client rule)
- [ ] PDT-097 — Logging writes a rep-attributed "linkedin" timeline activity ("<outcome> — <notes>") — components/LogLinkedInDialog.tsx:72 — activitiesApi.create (POST /api/v1/activities/)
- [ ] PDT-098 — From a Tasks cadence LinkedIn step, logging also advances that step — components/LogLinkedInDialog.tsx:69 — contactsApi.update (cadence_task_id)

## Account sourcing and accounts (`/account-sourcing`, `/marketing-inbound/accounts`)

### Page shell and tabs (`pages/AccountSourcing.tsx`)
- [ ] ACC-001 — Switch between three tabs: Accounts (default), Recent Imports (count shows "50+" when capped) and Needs Review; the tab is kept in the `tab` URL param — pages/AccountSourcing.tsx:1994 — (client-only)
- [ ] ACC-002 — Needs Review appears only for admins; a stale `tab=review` in the URL or saved filters falls back to Accounts for everyone else — pages/AccountSourcing.tsx:1505 — (admin)
- [ ] ACC-003 — Refresh button reloads the list, KPI strip, recent imports and journey funnel together; out-of-order responses are dropped — pages/AccountSourcing.tsx:2078 — listCompaniesPaginated + summary + listBatches + recotapSummary
- [ ] ACC-004 — Deep link `?new=company&name=<X>` (used by meeting pages) opens "Add accounts manually" pre-filled with the name, then strips the params — pages/AccountSourcing.tsx:1333 — (client-only)

### Marketing Inbound variant (`/marketing-inbound/accounts`)
- [ ] ACC-005 — The same screen lists only marketing-origin accounts: the list, KPI summary, count probe and Recent Imports send `origin=marketing` — lib/api/core.ts:110 — withLeadOrigin (GET /api/v1/account-sourcing/companies | summary | batches?origin=marketing)
- [ ] ACC-006 — Bulk import and manual add create Marketing Inbound accounts and batches — lib/api/core.ts:116 — accountSourcingApi.upload / createManualCompany with origin=marketing
- [ ] ACC-007 — Filters and page are saved under a separate key (`crm.accountSourcing.filters.marketing`) — lib/filterStorage.ts:5 — (client-only)
- [ ] ACC-008 — The import template gains a "Channel" column with a sample value — pages/AccountSourcing.tsx:1710 — (client-only)
- [ ] ACC-009 — Manual add requires a Channel, and the event when the channel is Events (MarketingChannelSelect, MKT-019) — pages/AccountSourcing.tsx:1761 — createManualCompany marketing_channel
- [ ] ACC-010 — Clicking a row opens `/account-sourcing/:id`, which leaves the marketing shell; Back on the detail page always returns to `/account-sourcing` — pages/AccountSourcing.tsx:487 — (client-only)

### Toolbar and More menu
- [ ] ACC-011 — "Add Accounts" opens the manual-add modal — pages/AccountSourcing.tsx:2023 — (admin)
- [ ] ACC-012 — Bulk-import accounts from a .csv or .xlsx file (other types get an error toast; button shows "Uploading…"); the Classification column carries TAL verdicts — pages/AccountSourcing.tsx:192 — accountSourcingApi.upload (POST /api/v1/account-sourcing/upload, multipart) (admin)
- [ ] ACC-013 — An "Upload received" modal appears after upload; if the batch needs TAL review (verdicts not all Target) the review modal opens automatically — pages/AccountSourcing.tsx:1724 — (client-only)
- [ ] ACC-014 — "Run ICP Research" for all sourced accounts after a confirm (web search plus Claude, no Apollo/Hunter credits, about 15–30 s per company); a dismissible banner reports "Queued X of Y" — pages/AccountSourcing.tsx:2030 — accountSourcingApi.bulkIcpResearch (POST /api/v1/account-sourcing/companies/bulk-icp-research?unenriched_only=false) (admin)
- [ ] ACC-015 — "Enrich All" accounts after a confirm, with a dismissible "Queued X of Y" banner — pages/AccountSourcing.tsx:2054 — accountSourcingApi.bulkEnrichAll (POST /api/v1/account-sourcing/companies/bulk-enrich?unenriched_only=false) (admin)
- [ ] ACC-016 — "More ⋯" dropdown that closes on an outside click — pages/AccountSourcing.tsx:2092 — (client-only)
- [ ] ACC-017 — "Export Contacts": CSV of every sourced contact, or only the pinned import's contacts (account filters don't apply); file `sourced-contacts-YYYY-MM-DD.csv` — pages/AccountSourcing.tsx:2118 — accountSourcingApi.exportContactsCsv (GET /api/v1/account-sourcing/export-contacts?batch_id=)
- [ ] ACC-018 — "Export CSV" (labelled "Export CSV (filtered)" when filters are on): accounts CSV with the exact filters and sort on screen; file `sourced-companies-YYYY-MM-DD.csv` — pages/AccountSourcing.tsx:2149 — accountSourcingApi.exportCsv (GET /api/v1/account-sourcing/export)
- [ ] ACC-019 — Download the import template `beacon-account-sourcing-template.csv` (Company Name, Domain, Industry, AE, SDR, Classification, Contact, Title, Email, LinkedIn URL, Event) with a sample row — pages/AccountSourcing.tsx:1708 — (client-only) (admin)
- [ ] ACC-020 — "Bulk reassign owners" opens the BulkReassignUpload modal (ACC-098 onwards) — pages/AccountSourcing.tsx:2186 — (admin)
- [ ] ACC-021 — Clear Account Sourcing and Clear Workspace are deliberately not on this page; they live in Settings → Danger zone (hand-off) — pages/AccountSourcing.tsx:2197 — accountSourcingApi.resetData (POST /api/v1/account-sourcing/reset/{scope})

### KPI strip
- [ ] ACC-022 — Eight KPI tiles counted over the same filtered population as the list: Sourced, Hot, Warm, High Priority, Engaged, Researched, Target Verdicts (tooltip gives the Watch count) and Enrichment Gaps (unresolved domains plus unenriched accounts) — pages/AccountSourcing.tsx:2283 — accountSourcingApi.summary (GET /api/v1/account-sourcing/summary)
- [ ] ACC-023 — The Sourced tile clears all filters and returns to the Accounts tab — pages/AccountSourcing.tsx:2260 — (client-only)
- [ ] ACC-024 — Hot and Warm tiles filter by ICP tier and clear disposition and lane; a second click clears all filters — pages/AccountSourcing.tsx:2240 — icp_tier=
- [ ] ACC-025 — High Priority filters disposition=working and Engaged filters disposition=interested; a second click clears — pages/AccountSourcing.tsx:2250 — disposition=
- [ ] ACC-026 — Researched, Target Verdicts and Enrichment Gaps tiles toggle the Recent Imports tab — pages/AccountSourcing.tsx:2270 — (client-only)
- [ ] ACC-027 — Tiles carry explanatory tooltips; the active tile is highlighted and reads "Filtered — click to clear"; the grid is 2 columns on mobile and 4 at 769–1180 px — pages/AccountSourcing.tsx:124 — (client-only)

### Import progress card and TAL review
- [ ] ACC-028 — Import status card for the newest import the user hasn't dismissed: filename, progress message, uploader, time, processed/total, contacts found, current step, ETA ("N min remaining", "Estimating…" or "Finished"), Target/Watch verdict counts and a progress bar — pages/AccountSourcing.tsx:1812 — accountSourcingApi.listBatches
- [ ] ACC-029 — The card sits above the table while pending, processing or awaiting review, and moves below the table once completed — pages/AccountSourcing.tsx:2366 — (client-only)
- [ ] ACC-030 — While an import is in flight the page polls every 8 s with a silent reload, skipping ticks while the tab is hidden — pages/AccountSourcing.tsx:1696 — listCompaniesPaginated + summary + listBatches + recotapSummary
- [ ] ACC-031 — "Refresh progress" button on a running import — pages/AccountSourcing.tsx:1907 — same calls as ACC-003
- [ ] ACC-032 — "Close card" on a completed import; the dismissal is remembered in localStorage `account-sourcing-dismissed-batches` — pages/AccountSourcing.tsx:1892 — (client-only)
- [ ] ACC-033 — "Review TAL verdicts" and "Continue enrichment" buttons on an import awaiting confirmation; both open the review modal — pages/AccountSourcing.tsx:1855 — (client-only)
- [ ] ACC-034 — Review TAL verdicts modal shows Target, Watch, Non-target and Unknown counts plus the server's message — pages/AccountSourcing.tsx:3445 — (client-only)
- [ ] ACC-035 — Cancel enrichment for an import awaiting review — pages/AccountSourcing.tsx:3497 — accountSourcingApi.cancelBatch (POST /api/v1/account-sourcing/batches/{id}/cancel) (server: admin)
- [ ] ACC-036 — Continue enrichment with force, followed by an "Enrichment started" modal — pages/AccountSourcing.tsx:3513 — accountSourcingApi.confirmBatch (POST /api/v1/account-sourcing/batches/{id}/confirm {force:true}) (server: admin)

### Filters, search and sort (Accounts tab)
- [ ] ACC-037 — The filter bar sticks to the top (static on mobile) — pages/AccountSourcing.tsx:2507 — (client-only)
- [ ] ACC-038 — "Search companies…" box, debounced 250 ms; the server matches name, domain, industry, rep, disposition and lane — pages/AccountSourcing.tsx:2522 — accountSourcingApi.listCompaniesPaginated (GET /api/v1/account-sourcing/companies?q=)
- [ ] ACC-039 — View selector: All accounts or My accounts ("mine" = you hold the AE or the SDR slot) — pages/AccountSourcing.tsx:2540 — owner_id=
- [ ] ACC-040 — SDR Assigned multi-select, including "Unassigned" — pages/AccountSourcing.tsx:2561 — sdr_id= (`__unassigned__`)
- [ ] ACC-041 — Status multi-select: Cold, In Progress, Meeting Booked, Meeting Done, In Pipeline, Not a Fit, DND, Reach Out Later, No status; picking Not a Fit or DND shows the disabled accounts the server hides by default — pages/AccountSourcing.tsx:2571 — account_status= (`unset`)
- [ ] ACC-042 — Sort: Newest first, ICP score high to low, "Priority (this page)", Enriched first, Needs enrichment first, Company A → Z, Z → A; all server-side except Priority, which is computed in the browser for the current page only — pages/AccountSourcing.tsx:2580 — sort= & order=
- [ ] ACC-043 — "More filters" toggle shows the count of active hidden filters and opens by itself when a hidden filter was restored — pages/AccountSourcing.tsx:2604 — (client-only)
- [ ] ACC-044 — ICP Tier filter: Hot, Warm, Monitor, Cold — pages/AccountSourcing.tsx:2710 — icp_tier=
- [ ] ACC-045 — AE Assigned filter, including Unassigned — pages/AccountSourcing.tsx:2720 — ae_id=
- [ ] ACC-046 — Disposition filter: Unreviewed, Working, Interested, Nurture, Not Interested, Bad Fit, Do Not Target — pages/AccountSourcing.tsx:2730 — disposition= (`__empty__`)
- [ ] ACC-047 — Outreach Lane filter: Auto/Unset, Warm Intro, Event Follow-up, Cold Operator, Cold Strategic — pages/AccountSourcing.tsx:2739 — recommended_outreach_lane=
- [ ] ACC-048 — Journey Stage filter: Unaware, Aware, Consideration, Opportunity, Customer, Not scored — pages/AccountSourcing.tsx:2748 — journey_stage= (`not_scored`)
- [ ] ACC-049 — Headquarters continent filter: Asia, Africa, Europe, Australia, North America, South America, Other/Unrecognized, No headquarters — pages/AccountSourcing.tsx:2757 — headquarters_continent=
- [ ] ACC-050 — Event filter built from the workspace event list, plus "No event" — pages/AccountSourcing.tsx:2766 — eventsApi.list (GET /api/v1/events); event= joined with "||"
- [ ] ACC-051 — Advanced Filter modal: filter accounts by number of prospects using >, <, = or between; Clear, Cancel and Apply; it reopens with the current rule, and the button shows "•" when a rule is active — pages/AccountSourcing.tsx:2777 — prospects_min= / prospects_max=
- [ ] ACC-052 — "Download filtered (N)": every matching account in the current sort, shown only when filters are on; file `sourced-companies-filtered-YYYY-MM-DD.csv` — pages/AccountSourcing.tsx:2802 — accountSourcingApi.exportCsv (GET /api/v1/account-sourcing/export)
- [ ] ACC-053 — "x–y of N" counter in the filter bar — pages/AccountSourcing.tsx:2626 — (client-only)
- [ ] ACC-054 — "Reset filters" clears everything, including the prospect-count rule — pages/AccountSourcing.tsx:2629 — (client-only)
- [ ] ACC-055 — Removable "Import · <filename>" chip when an import drill-in is pinned — pages/AccountSourcing.tsx:2670 — batch_id=
- [ ] ACC-056 — Filters, sort, page and tab are kept in URL params (q, owner, own, sdr, tier, disp, status, lane, journey, hq, ev, batch, sort, pg, pmin, pmax, tab) and mirrored to localStorage `crm.accountSourcing.filters`; the URL wins and a bare path restores the saved view — pages/AccountSourcing.tsx:1196 — (client-only)
- [ ] ACC-057 — Any filter or sort change resets to page 1 (except on first mount); a saved page past the end snaps to the last page — pages/AccountSourcing.tsx:1523 — (client-only)

### Account list
- [ ] ACC-058 — Each row shows an initial avatar, name, and domain · industry; placeholder `.unknown` domains show as "Domain unresolved" — pages/AccountSourcing.tsx:455 — accountSourcingApi.listCompaniesPaginated
- [ ] ACC-059 — Signal chips per row: event chips, ICP tier (only when scored), account status pill, disposition, journey stage (tooltip says whether it came from a CRM deal or Recotap intent), "Intent · Hot/Warm/Cold" and HQ location — pages/AccountSourcing.tsx:530 — (client-only)
- [ ] ACC-060 — Click a row to open the account detail page — pages/AccountSourcing.tsx:487 — (client-only)
- [ ] ACC-061 — Inline AE and SDR chips per row (first name, full name in tooltip) through AssignDropdown; read-only for non-owners; the list reloads after a change — pages/AccountSourcing.tsx:562 — assignmentsApi.assignCompany (PATCH /api/v1/assignments/company/{id}) (owner/admin; account slots admin-only per PRO-176)
- [ ] ACC-062 — Desktop column header (Account / Signals / AE · SDR); rows stack as cards at ≤980 px and the owner chips hide at ≤768 px — pages/AccountSourcing.tsx:427 — (mobile)
- [ ] ACC-063 — Empty states: "No companies match these filters." and "No companies sourced yet." — pages/AccountSourcing.tsx:2839 — (client-only)
- [ ] ACC-064 — Pagination at 40 per page: Previous, Next, "Page X / Y" and "Showing a–b of N sourced companies" — pages/AccountSourcing.tsx:3046, :1189 — accountSourcingApi.listCompaniesPaginated skip/limit

### Admin selection and bulk actions
- [ ] ACC-065 — Row checkboxes plus a header box that selects every visible row — pages/AccountSourcing.tsx:3038 — (client-only) (admin)
- [ ] ACC-066 — Selection bar reads "N selected" or "N match these filters", with "Select visible page" / "Clear page" and "Clear" — pages/AccountSourcing.tsx:2850 — (client-only) (admin)
- [ ] ACC-067 — The selection is trimmed to rows still loaded after paging or filtering — pages/AccountSourcing.tsx:1742 — (client-only)
- [ ] ACC-068 — Export the selected accounts to `sourced-companies-selected-YYYY-MM-DD.csv`; errors show inline — pages/AccountSourcing.tsx:2941 — accountSourcingApi.exportCsv company_ids= (admin)
- [ ] ACC-069 — "Add to event" for the selected accounts (EventTagModal, MKT-025), with a toast and an event-list refresh — pages/AccountSourcing.tsx:2976 — eventsApi.tag (POST /api/v1/events/tag) (admin)
- [ ] ACC-070 — "Assign AE →" for the selected accounts; the teammates offered are SDR, AE, admin and agency users — pages/AccountSourcing.tsx:2990 — assignmentsApi.bulkAssignCompanies (PATCH /api/v1/assignments/bulk-companies) (admin)
- [ ] ACC-071 — "Assign SDR →" for the selected accounts — pages/AccountSourcing.tsx:3014 — assignmentsApi.bulkAssignCompanies role=sdr (admin)
- [ ] ACC-072 — "Assign all N matching…" acts on every page of the filtered set; shown only when filters are on — pages/AccountSourcing.tsx:2895 — (admin)
- [ ] ACC-073 — Assign-all modal: choose the SDR or AE slot and a teammate; copy explains that prospects follow the account and an SDR hand-off resets outreach; the result toast reports skipped rows and prospects left with their own rep — pages/AccountSourcing.tsx:3300 — accountSourcingApi.assignCompaniesByFilter (PATCH /api/v1/assignments/companies/by-filter?…, expected_total) (admin)
- [ ] ACC-074 — Guard against the set changing size: on a 409 the page re-counts the matching accounts and asks the admin to confirm again — pages/AccountSourcing.tsx:1641 — accountSourcingApi.countCompanies (GET /api/v1/account-sourcing/companies?limit=1)

### Recotap buying-journey funnel
- [ ] ACC-075 — Buying Journey band below the table, filtered like the list: 5 stage tiles (count, bar, "N deal · N intent" split), a "Recotap + CRM" badge, scored / not-in-Recotap / awaiting-score counts, and Hot, Warm, Cold and "No score" chips — pages/AccountSourcing.tsx:281 — accountSourcingApi.recotapSummary (GET /api/v1/account-sourcing/recotap/summary)
- [ ] ACC-076 — Click a stage tile to filter the list to that journey stage; click again to clear — pages/AccountSourcing.tsx:3100 — journey_stage=
- [ ] ACC-077 — "Sync Recotap": pulls live signals (seeds sample data outside prod), links accounts, derives CRM stages, then reloads; not role-gated in the UI — pages/AccountSourcing.tsx:1439 — accountSourcingApi.recotapRefresh (POST /api/v1/account-sourcing/recotap/refresh)

### Recent Imports tab
- [ ] ACC-078 — List of the 50 most recent imports, with a "Showing the 50 most recent" note when capped and an empty state — pages/AccountSourcing.tsx:3139 — accountSourcingApi.listBatches (GET /api/v1/account-sourcing/batches?limit=50)
- [ ] ACC-079 — Each import card shows filename, creator and time, plus tiles for Status, Accounts (processed/total), Contacts, Verdicts, Skipped and Failed — pages/AccountSourcing.tsx:3150 — accountSourcingApi.listBatches
- [ ] ACC-080 — "View accounts (N)" pins the import as a filter, switches to Accounts and scrolls to the top — pages/AccountSourcing.tsx:3170 — batch_id=
- [ ] ACC-081 — Download one import's companies as `<file>-companies.csv` — pages/AccountSourcing.tsx:3184 — accountSourcingApi.exportCsv batch_id=
- [ ] ACC-082 — Download one import's contacts as `<file>-contacts.csv` — pages/AccountSourcing.tsx:3194 — accountSourcingApi.exportContactsCsv batch_id=
- [ ] ACC-083 — Expandable list of import errors (row name and error text) — pages/AccountSourcing.tsx:3226 — (client-only)

### Needs Review tab: data-health queue
- [ ] ACC-084 — Data-quality report with the time it was generated and a "Re-run report" button — pages/AccountSourcing.tsx:852 — accountSourcingApi.dataHealth (GET /api/v1/account-sourcing/data-health?limit=200) (admin)
- [ ] ACC-085 — Each section shows its total and "Showing X of Y"; "Load all" raises the per-section limit to 2000 — pages/AccountSourcing.tsx:639 — accountSourcingApi.dataHealth limit=2000 (admin)
- [ ] ACC-086 — Every fix asks for confirmation, shows a success or failure toast, and removes the resolved rows without a refetch — pages/AccountSourcing.tsx:779 — (admin)
- [ ] ACC-087 — Open the related account from any review row — pages/AccountSourcing.tsx:888 — (client-only)
- [ ] ACC-088 — SDR conflicts: set the account's SDR to the prospects' SDR ("Account → X") — pages/AccountSourcing.tsx:903 — assignmentsApi.assignCompany (PATCH /api/v1/assignments/company/{id}) (admin)
- [ ] ACC-089 — SDR conflicts: move the conflicting prospects to the account's SDR, with a warning that this resets their outreach progress — pages/AccountSourcing.tsx:922 — accountSourcingApi.getContacts (GET /api/v1/account-sourcing/companies/{id}/contacts) + assignmentsApi.assignContact (PATCH /api/v1/assignments/contact/{id}) (admin)
- [ ] ACC-090 — Missing alias domains, grouped per account and domain (tooltip lists up to 12 prospects with evidence): "Add <domain> as alias" clears every prospect on that domain at once — pages/AccountSourcing.tsx:955 — accountSourcingApi.addAliasDomain (GET then PUT /api/v1/account-sourcing/companies/{id} additional_domains) (admin)
- [ ] ACC-091 — Misattached prospects: "Move to <account that owns the domain>", or "Handle manually" when there is no target — pages/AccountSourcing.tsx:1031 — accountSourcingApi.relinkContactCompany (PUT /api/v1/contacts/{id} company_id) (admin)
- [ ] ACC-092 — Domain corrections: set the suggested domain as primary — pages/AccountSourcing.tsx:1142 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id} domain) (admin)
- [ ] ACC-093 — Domain corrections: keep the primary domain and add the suggestion as an alias — pages/AccountSourcing.tsx:1159 — accountSourcingApi.addAliasDomain (admin)
- [ ] ACC-094 — Domain corrections where another live account already owns the domain: "Merge candidate" badge plus "Open to merge" — pages/AccountSourcing.tsx:1127 — (client-only) (admin)

### Add accounts manually modal
- [ ] ACC-095 — Paste one company per line, optionally followed by a domain after a comma or pipe; format help is shown — pages/AccountSourcing.tsx:3545 — (admin)
- [ ] ACC-096 — Optional AE and SDR (teammates with admin, AE, SDR or agency roles) — pages/AccountSourcing.tsx:3613 — (admin)
- [ ] ACC-097 — "Create & enrich" makes one manual company plus enrichment batch per line, shows a success modal and switches to Recent Imports; empty input shows "Add at least one company name." — pages/AccountSourcing.tsx:1755 — accountSourcingApi.createManualCompany (POST /api/v1/account-sourcing/companies/manual) (admin)

### BulkReassignUpload (`components/BulkReassignUpload.tsx`, "Bulk reassign owners" modal)
- [ ] ACC-098 — Upload a .csv or .xlsx with an account or domain column plus ae and/or sdr columns; a blank cell keeps the owner and "unassign" clears it — components/BulkReassignUpload.tsx:120 — (admin)
- [ ] ACC-099 — Choosing a file runs a dry-run preview automatically; nothing is written yet — components/BulkReassignUpload.tsx:80 — assignmentsApi.bulkAssignUpload (POST /api/v1/assignments/bulk-upload?dry_run=true, multipart) (admin)
- [ ] ACC-100 — Preview summary pills (Will change, No change, Not found, Ambiguous, Unknown rep, No account cell) with counts, and a warning about skipped rows — components/BulkReassignUpload.tsx:192 — (admin)
- [ ] ACC-101 — Preview table: row #, account (with a message), AE from → to, SDR from → to, status — components/BulkReassignUpload.tsx:223 — (admin)
- [ ] ACC-102 — "Apply N reassignments" (disabled at 0); the plan is re-derived server-side; afterwards the modal closes and the list reloads — components/BulkReassignUpload.tsx:94 — assignmentsApi.bulkAssignUpload dry_run=false (admin)
- [ ] ACC-103 — Success banner: AE and SDR slots changed, accounts affected, prospects that followed — components/BulkReassignUpload.tsx:178 — (admin)
- [ ] ACC-104 — "Start over" and "Close", plus a note that reassigning an SDR resets the account's outreach counters — components/BulkReassignUpload.tsx:137 — (admin)

## Account detail (`/account-sourcing/:id`)

### Page load and states (`pages/AccountSourcingCompanyDetail.tsx`)
- [ ] ADT-001 — Load the account and its contacts; the page is keyed by id, so moving to another account discards loads, polls and drafts still in flight — pages/AccountSourcingCompanyDetail.tsx:916 — accountSourcingApi.getCompany (GET /api/v1/account-sourcing/companies/{id}); accountSourcingApi.getContacts (GET /api/v1/account-sourcing/companies/{id}/contacts)
- [ ] ADT-002 — Tombstone screen for a merged account ("merged into X" with "Open X") or a deleted one ("deleted on <date>"; admins see "Restore it from Settings → Trash", others "an admin can restore it") — pages/AccountSourcingCompanyDetail.tsx:1251 — trashApi.companyTombstone (GET /api/v1/companies/{id}/tombstone)
- [ ] ADT-003 — Plain "Company not found." state for a bad id — pages/AccountSourcingCompanyDetail.tsx:1314 — (client-only)
- [ ] ADT-004 — "Back to Account Sourcing" button — pages/AccountSourcingCompanyDetail.tsx:1520 — (client-only)

### Header
- [ ] ADT-005 — Header shows an "Account intelligence" label, name and ICP tier · score/100; Priority band · score and Interest level badges are computed in the browser — pages/AccountSourcingCompanyDetail.tsx:1547 — (client-only)
- [ ] ADT-006 — Account status pills (8 statuses); clicking the active one clears it; the change shows at once and rolls back on error — pages/AccountSourcingCompanyDetail.tsx:1586 — accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id} account_status) (owner/admin)
- [ ] ADT-007 — Not a Fit, Reach Out Later and DND require a reason of at least 5 characters (modal); it is saved to status history and shown under the status — pages/AccountSourcingCompanyDetail.tsx:2818 — accountSourcingApi.updateCompany account_status_reason (owner/admin)
- [ ] ADT-008 — Disabling an account (Not a Fit or DND) toasts that its prospects are hidden from Prospecting, pulled from Instantly campaigns and their sequences ended; re-enabling toasts that campaigns stay paused — pages/AccountSourcingCompanyDetail.tsx:1444 — (server cascade on updateCompany)
- [ ] ADT-009 — Add and remove event tags (EventTagEditor, MKT-026) — pages/AccountSourcingCompanyDetail.tsx:1628 — eventsApi.tag (owner/admin)
- [ ] ADT-010 — Outbound Summary notes: saved on blur or with Save, shows "Saved", rolls back on error — pages/AccountSourcingCompanyDetail.tsx:1638 — accountSourcingApi.updateCompany outbound_summary (owner/admin)
- [ ] ADT-011 — Provenance bar (ProvenanceBar, PDT-089); the page works out the source (CSV upload, ClickUp import, account sourcing or upload) and the uploader, and passes created/updated/enriched times — pages/AccountSourcingCompanyDetail.tsx:1699 — (client-only)
- [ ] ADT-012 — Recotap signals panel: "Sample data" or "Live from Recotap" badge; journey stage, engagement, account score, ICP fit and HQ; Advertising, Website, G2 and Bombora intent scores; "Not yet scored" when empty — pages/AccountSourcingCompanyDetail.tsx:129 — (from getCompany)
- [ ] ADT-013 — Meta chips: domain, industry, funding stage, employee count, category, HQ, region — pages/AccountSourcingCompanyDetail.tsx:1726 — (client-only)
- [ ] ADT-014 — Edit the domain inline (Enter saves, Escape cancels; http(s):// and a trailing "/" are stripped) — pages/AccountSourcingCompanyDetail.tsx:1366 — accountSourcingApi.updateCompany domain (owner/admin)
- [ ] ADT-015 — "Visit site" link, hidden when the domain is unresolved — pages/AccountSourcingCompanyDetail.tsx:1833 — (client-only)
- [ ] ADT-016 — Company summary paragraph (AI description, or fallback text) — pages/AccountSourcingCompanyDetail.tsx:1838 — (client-only)
- [ ] ADT-017 — Warning banner for an unresolved placeholder domain or incomplete enrichment, with a "Fix domain" shortcut — pages/AccountSourcingCompanyDetail.tsx:1844 — (owner/admin)
- [ ] ADT-018 — Use Case multi-select over 6 product lines; changes apply immediately and the menu closes on an outside click — pages/AccountSourcingCompanyDetail.tsx:1488 — accountSourcingApi.updateCompany use_case (owner/admin)
- [ ] ADT-019 — Footer with Enriched and Created timestamps — pages/AccountSourcingCompanyDetail.tsx:2293 — (client-only)

### Action column
- [ ] ADT-020 — "Opportunities" opens the account's opportunities list (AccountOpportunitiesModal → deal drawer); the page reloads on close — pages/AccountSourcingCompanyDetail.tsx:2017 — (hand-off)
- [ ] ADT-021 — "Tasks" opens the Task Center for the account — pages/AccountSourcingCompanyDetail.tsx:2024 — TaskCenterModal (hand-off)
- [ ] ADT-022 — "Account Activity (N)" button; the modal shows the latest 8 entries — pages/AccountSourcingCompanyDetail.tsx:2031 — (client-only)
- [ ] ADT-023 — "Refresh ICP Research": starts research with a status banner (running, success, warning, error) and toasts, then polls every 5 s up to 18 times until the research data changes — pages/AccountSourcingCompanyDetail.tsx:2046 — accountSourcingApi.icpResearch (POST /api/v1/account-sourcing/companies/{id}/icp-research) + getCompany/getContacts polling (owner/admin)
- [ ] ADT-024 — "Re-enrich", polling every 5 s up to 18 times until enriched_at changes — pages/AccountSourcingCompanyDetail.tsx:2119 — accountSourcingApi.reEnrichCompany (POST /api/v1/account-sourcing/companies/{id}/re-enrich) (owner/admin)
- [ ] ADT-025 — "Add to Deal" (labelled "Move to Deal" for marketing-origin accounts) opens the deal modal — pages/AccountSourcingCompanyDetail.tsx:2143 — (owner/admin)
- [ ] ADT-026 — "Launch to Instantly": prompts for the sending email and a campaign name (default "<Company> Outreach"); an alert reports pushed, failed, skipped (do-not-contact, not interested, meeting booked) and the campaign id — pages/AccountSourcingCompanyDetail.tsx:2153 — outreachApi.launchCompanyCampaign (POST /api/v1/outreach/launch-company/{id}) (owner/admin)
- [ ] ADT-027 — "Delete Account": confirm, soft delete (restorable), then back to the list — pages/AccountSourcingCompanyDetail.tsx:2174 — companiesApi.delete (DELETE /api/v1/companies/{id}) (admin)
- [ ] ADT-028 — Domains card: primary domain and alias chips, with a note that aliases count for prospect matching and the "Check mapping" badge — pages/AccountSourcingCompanyDetail.tsx:2186 — (client-only)
- [ ] ADT-029 — Add an alias domain with Enter or Add; it is lower-cased and de-duplicated; a clash with another account shows a toast — pages/AccountSourcingCompanyDetail.tsx:1398 — accountSourcingApi.updateCompany additional_domains (admin)
- [ ] ADT-030 — Remove an alias domain (×) — pages/AccountSourcingCompanyDetail.tsx:2194 — accountSourcingApi.updateCompany additional_domains (admin)
- [ ] ADT-031 — Merge another account into this one: pick the duplicate (SearchableCompanySelect) and confirm; its prospects, deals, meetings and history move here, its domains become aliases and it is soft-deleted; a toast gives the moved counts — pages/AccountSourcingCompanyDetail.tsx:1406 — accountSourcingApi.mergeCompany (POST /api/v1/account-sourcing/companies/{id}/merge) (admin)
- [ ] ADT-032 — Account Team: assign the account AE and SDR, which become the default team on its prospects (AssignDropdown) — pages/AccountSourcingCompanyDetail.tsx:2253 — assignmentsApi.assignCompany (PATCH /api/v1/assignments/company/{id}) (owner/admin; account slots admin-only per PRO-176)
- [ ] ADT-033 — Non-owners see "View only — edits are limited to the assigned AE/SDR and admins" — pages/AccountSourcingCompanyDetail.tsx:2287 — (client-only)
- [ ] ADT-034 — Opportunity Details sidebar card, with name, stage and amount chips when data exists — pages/AccountSourcingCompanyDetail.tsx:615 — (client-only)
- [ ] ADT-035 — Opportunity Details modal: read view, then Edit, Cancel and Save; Escape or a backdrop click closes it — pages/AccountSourcingCompanyDetail.tsx:664 — (owner/admin to edit)
- [ ] ADT-036 — Core deal fields on the account: name, amount, ARR, multiyear license fee, service fee, owner, solution engineer, type, sales category, stage, forecast category, probability, geolocation, close date, POC start date, POC status, AOP doc link, MSP doc link — pages/AccountSourcingCompanyDetail.tsx:720 — companiesApi.patch (PATCH /api/v1/companies/{id})
- [ ] ADT-037 — MEDDPICC fields on the account: business initiatives, business pains and their size, who is impacted (business), technical pains and their size, who is impacted (technical), metrics, decision criteria, economic buyer, EB top-2 priorities, decision process, paper process, champion, champion's win, competition — pages/AccountSourcingCompanyDetail.tsx:762 — companiesApi.patch
- [ ] ADT-038 — Current Deal Status free text — pages/AccountSourcingCompanyDetail.tsx:794 — companiesApi.patch

### Intelligence sections
- [ ] ADT-039 — Metric cards: ICP Score, TAL Verdict (classification and fit type), Research Quality (evidence level and score), Best Entry persona, Priority — pages/AccountSourcingCompanyDetail.tsx:2298 — (client-only)
- [ ] ADT-040 — Clicking the Contacts metric card scrolls to Stakeholders — pages/AccountSourcingCompanyDetail.tsx:2330 — (client-only)
- [ ] ADT-041 — Account Thesis: what the company does and why its implementations are complex, fit summary and intent summary, each with source chips — pages/AccountSourcingCompanyDetail.tsx:2339 — (client-only)
- [ ] ADT-042 — Sales Brief (only when AI analysis exists): analysed time, confidence, "AI-researched" and evidence badges; ICP Fit /10, Intent /10 and Financial capacity cards with revenue sources — pages/AccountSourcingCompanyDetail.tsx:2364 — (client-only)
- [ ] ADT-043 — Sales Brief lists: Why Beacon Should Care, Why Now, How To Engage, What To Say First, each with sources — pages/AccountSourcingCompanyDetail.tsx:2412 — (client-only)
- [ ] ADT-044 — Positive signal cards (Hiring, Leadership, Expansion, Events, Proof) with sources; "none observed" and "not analyzed" values are hidden — pages/AccountSourcingCompanyDetail.tsx:2433 — (client-only)
- [ ] ADT-045 — Negative signal cards (AI Overlap, Constraints, Contraction, Build vs Buy, AI Acquisition), or "No negative signals detected" — pages/AccountSourcingCompanyDetail.tsx:2456 — (client-only)
- [ ] ADT-046 — Implementation Cycle: Enterprise, Mid-market, Minimum, key drivers and evidence — pages/AccountSourcingCompanyDetail.tsx:2474 — (client-only)
- [ ] ADT-047 — Action Plan with the Outreach Strategy — pages/AccountSourcingCompanyDetail.tsx:2515 — (client-only)
- [ ] ADT-048 — Recent News & Signals: hiring, funding and investment, product and partnership news cards that open the source; unsafe URLs render as plain cards — pages/AccountSourcingCompanyDetail.tsx:2527 — (client-only)
- [ ] ADT-049 — Competitive Landscape: competitor cards with "Visit site" and a pitch angle, plus a partial-research warning — pages/AccountSourcingCompanyDetail.tsx:2563 — (client-only)
- [ ] ADT-050 — Source chips open the evidence in a new tab; unsafe URL schemes stay plain text — pages/accountSourcingCompanyDetailShared.tsx:355 — (client-only)

### Stakeholders
- [ ] ADT-051 — Stakeholders section with a count, and a banner saying research is not pulling contacts automatically right now — pages/AccountSourcingCompanyDetail.tsx:2597 — accountSourcingApi.getContacts
- [ ] ADT-052 — Priority / All toggle; "Priority" means buyer, champion, evaluator or implementation-owner personas, or engineering, product, PS, implementation or data titles — pages/accountSourcingCompanyDetailShared.tsx:162 — (client-only)
- [ ] ADT-053 — Buying-committee summary chips by persona, with counts — pages/AccountSourcingCompanyDetail.tsx:2650 — (client-only)
- [ ] ADT-054 — "Add Stakeholder" button — pages/AccountSourcingCompanyDetail.tsx:2638 — (owner/admin)
- [ ] ADT-055 — Add Stakeholder modal: first and last name required; title, buying-committee role (Champion, Economic Buyer, Technical Evaluator, Influencer, Implementation Owner, Blocker), email, phone and LinkedIn — pages/AccountSourcingCompanyDetail.tsx:3162 — contactsApi.create (POST /api/v1/contacts/)
- [ ] ADT-056 — "Select all" and per-stakeholder checkboxes with a selected count — pages/AccountSourcingCompanyDetail.tsx:2683 — (owner/admin)
- [ ] ADT-057 — "Add N to sequence": pick a sequence (step count and Team badge shown) and enroll each selected stakeholder; those already in an active sequence are skipped and counted in the toast — pages/AccountSourcingCompanyDetail.tsx:3073 — sequencesApi.list (GET /api/v1/sequences); sequencesApi.enroll (POST /api/v1/sequences/enroll)
- [ ] ADT-058 — Open a stakeholder's prospect page (`/account-sourcing/contacts/:id`) by clicking the card, pressing Enter, the name link or "Open prospect" — pages/AccountSourcingCompanyDetail.tsx:192 — (client-only)
- [ ] ADT-059 — Stakeholder card shows event chips (up to 2), title and email, with "verified" and "N% conf" badges — pages/AccountSourcingCompanyDetail.tsx:255 — (client-only)
- [ ] ADT-060 — Per-stakeholder prospect status with a reason (ContactStatusBar, PDT-088); Meeting Booked and Meeting Done also set the account's status; the change rolls back on error — pages/AccountSourcingCompanyDetail.tsx:201 — accountSourcingApi.updateContact (PUT /api/v1/account-sourcing/contacts/{id}) + updateCompany (owner/admin)
- [ ] ADT-061 — "Automated progress" score and summary per stakeholder — pages/AccountSourcingCompanyDetail.tsx:284 — (client-only)
- [ ] ADT-062 — Conversation starter, warm path and the first two talking points per stakeholder — pages/AccountSourcingCompanyDetail.tsx:299 — (client-only)
- [ ] ADT-063 — Persona chip per stakeholder — pages/AccountSourcingCompanyDetail.tsx:316 — (client-only)
- [ ] ADT-064 — Email button opens Gmail compose in a new tab — pages/AccountSourcingCompanyDetail.tsx:326 — (client-only)
- [ ] ADT-065 — "Log LinkedIn" (needs a LinkedIn URL) opens LogLinkedInDialog (PDT-094); a toast confirms — pages/AccountSourcingCompanyDetail.tsx:342 — (owner/admin)
- [ ] ADT-066 — Log a call (needs a phone number) in the call disposition drawer (PDT-064) — pages/AccountSourcingCompanyDetail.tsx:347 — (AE/SDR/admin or owner)
- [ ] ADT-067 — Tasks for one stakeholder — pages/AccountSourcingCompanyDetail.tsx:360 — TaskCenterModal (hand-off)
- [ ] ADT-068 — Per-stakeholder "Add to sequence" (AddToSequenceButton, SEQ-017) — pages/AccountSourcingCompanyDetail.tsx:364 — (owner/admin)
- [ ] ADT-069 — "Enriched" timestamp per stakeholder — pages/AccountSourcingCompanyDetail.tsx:366 — (client-only)

### Modals and mobile
- [ ] ADT-070 — Account Activity modal: add a note with Save or ⌘/Ctrl+Enter; entries show notes highlighted, actor name and email ("By system" otherwise) and time — pages/AccountSourcingCompanyDetail.tsx:2859 — accountSourcingApi.addCompanyNote (POST /api/v1/account-sourcing/companies/{id}/notes) (owner/admin to add)
- [ ] ADT-071 — Add / Move to Deal modal: deal name pre-filled with the account name (a number appended if deals exist); chips for existing deals open them; value, close date, and stage from settings (fallback stages if settings fail; default first active stage) — pages/AccountSourcingCompanyDetail.tsx:2976 — dealsApi.list (GET /api/v1/deals/?company_id=); settingsApi.getDealStages (GET /api/v1/settings/deal-stages)
- [ ] ADT-072 — Duplicate-name guard: if the name matches an existing deal, that deal opens instead of creating a new one, with an info toast — pages/AccountSourcingCompanyDetail.tsx:1335 — (client-only)
- [ ] ADT-073 — "Create deal" shows a success toast and navigates to `/deals/:id`; an empty name shows "Deal name is required." — pages/AccountSourcingCompanyDetail.tsx:1344 — dealsApi.create (POST /api/v1/deals/)
- [ ] ADT-074 — At ≤768 px the header and sidebar stack into one column with tighter padding — pages/AccountSourcingCompanyDetail.tsx:1507 — (mobile)

## Companies (`/companies`, `/companies/:id`)

### Companies list (`pages/Companies.tsx`)
- [ ] CMP-001 — Browse every account (all pages are fetched) with a count chip — pages/Companies.tsx:34 — companiesApi.listAll (GET /api/v1/companies/?skip=&limit=, all pages)
- [ ] CMP-002 — Search by account name or domain (in the browser) — pages/Companies.tsx:71 — (client-only)
- [ ] CMP-003 — Toggle "Rank by ICP" to sort by ICP score, highest first — pages/Companies.tsx:77 — (client-only)
- [ ] CMP-004 — Toggle "Mine" to show only accounts where you are the AE or SDR — pages/Companies.tsx:89 — (client-only)
- [ ] CMP-005 — "Bulk Import CSV" goes to the CSV importer (`/import`) — pages/Companies.tsx:61 — (client-only)
- [ ] CMP-006 — Table columns: Company (avatar, name, domain), Industry, Employees, Funding, ICP Fit (bar and score), Tier chip (hot, warm, monitor, cold) — pages/Companies.tsx:122 — (client-only)
- [ ] CMP-007 — Open an account; rows link to the account-sourcing detail `/account-sourcing/:id`, not to `/companies/:id` — pages/Companies.tsx:140 — (client-only)
- [ ] CMP-008 — Delete an account after a confirm; the server soft-deletes it to Trash — pages/Companies.tsx:182, :6 — companiesApi.delete (DELETE /api/v1/companies/{id}) (admin)
- [ ] CMP-009 — Empty states: a first-run import hint, or "try a different search" — pages/Companies.tsx:109 — (client-only)
- [ ] CMP-010 — At ≤768 px table rows render as stacked cards with field labels — index.css:2286 — (mobile)

### Company detail (`pages/CompanyDetail.tsx`)
- [ ] CMP-011 — Load the account, all its stakeholders, deals and signals in parallel; if a side panel fails, an alert names what failed and offers Retry; if the account itself fails, the error shows with Retry — pages/CompanyDetail.tsx:177, :372 — companiesApi.get (GET /api/v1/companies/{id}); contactsApi.listAllForCompany (GET /api/v1/contacts/?company_id=, all pages); companiesApi.getDeals (GET /api/v1/companies/{id}/deals); signalsApi.getCompanySignals (GET /api/v1/signals/company/{id})
- [ ] CMP-012 — Go back — pages/CompanyDetail.tsx:344 — (client-only)
- [ ] CMP-013 — Re-enrich the account and wait: the page polls the enrichment task every second for up to 15 s, then reloads, showing Queuing…, Enriching…, Done ✓, Failed or Error — pages/CompanyDetail.tsx:230, :350 — enrichmentApi.triggerCompany (POST /api/v1/enrichment/company/{id}); enrichmentApi.taskStatus (GET /api/v1/enrichment/task/{taskId})
- [ ] CMP-014 — Delete the account after a confirm, then return to `/companies` (server soft delete) — pages/CompanyDetail.tsx:356 — companiesApi.delete (DELETE /api/v1/companies/{id}) (admin)
- [ ] CMP-015 — Hero: name, domain link (opens the website), industry, employee count, a vertical-aware blurb, tier chip, ICP chip and enriched date — pages/CompanyDetail.tsx:385, :402 — (client-only)
- [ ] CMP-016 — "Generate Outreach For All": AI-generate outreach sequences for every stakeholder; reports "N generated · M existed" — pages/CompanyDetail.tsx:219, :427 — outreachApi.bulkGenerate (POST /api/v1/outreach/bulk/{companyId})
- [ ] CMP-017 — Summary stats: ICP Score (points from max), Stakeholders (buyers and champions), Active Deals (open pipeline value), Signals — pages/CompanyDetail.tsx:434 — (client-only)
- [ ] CMP-018 — Account-fit progress bar (% match to ICP) — pages/CompanyDetail.tsx:462 — (client-only)
- [ ] CMP-019 — Generate an AI account brief — pages/CompanyDetail.tsx:211, :476 — intelligenceApi.getAccountBrief (GET /api/v1/intelligence/{companyId})
- [ ] CMP-020 — See the account's unified activity timeline with filters (UnifiedTimeline, PDT-090) — pages/CompanyDetail.tsx:502 — timelineApi.forCompany (GET /api/v1/companies/{id}/timeline)
- [ ] CMP-021 — Stakeholder cards: name, title, email, LinkedIn link, auto-stage chip, persona chip (Buyer, Champion, Tech Eval, Unknown) and automated progress; clicking a card opens `/contacts/:id` — pages/CompanyDetail.tsx:510, :524 — (client-only)
- [ ] CMP-022 — Generate an AI brief for one stakeholder, shown inline on the card — pages/CompanyDetail.tsx:297, :558 — contactsApi.getBrief (GET /api/v1/contacts/{id}/brief)
- [ ] CMP-023 — Open the outreach drawer for one stakeholder — pages/CompanyDetail.tsx:562, :853 — OutreachDrawer (hand-off to SEQ)
- [ ] CMP-024 — Delete a stakeholder after a confirm (hard delete with cascade) — pages/CompanyDetail.tsx:569 — contactsApi.delete (DELETE /api/v1/contacts/{id}) (server: admin/AE/SDR)
- [ ] CMP-025 — See up to 6 recent signals: funding/PR/news dot, title and summary — pages/CompanyDetail.tsx:631 — signalsApi.getCompanySignals (GET /api/v1/signals/company/{id})
- [ ] CMP-026 — Refresh signals; shows "N new signals" or "Signal refresh failed" — pages/CompanyDetail.tsx:249, :618 — signalsApi.refreshCompanySignals (POST /api/v1/signals/company/{id}/refresh)
- [ ] CMP-027 — Account Snapshot: Industry, Employees, ARR Estimate, Funding, Vertical, DAP tool — pages/CompanyDetail.tsx:660 — (client-only)
- [ ] CMP-028 — List the account's deals: the name links to `/pipeline?deal=<id>`, with the configured stage label, estimated close date and value — pages/CompanyDetail.tsx:686, :715 — companiesApi.getDeals (GET /api/v1/companies/{id}/deals)
- [ ] CMP-029 — Delete a deal after a confirm (soft delete) — pages/CompanyDetail.tsx:724 — dealsApi.delete (DELETE /api/v1/deals/{id}) (server: admin)
- [ ] CMP-030 — Create a deal for the account in a modal: name (required), value, stage (configured deal stages; defaults to the first), estimated close date; the deal list then refreshes, and a failed refresh is not reported as a failed create — pages/CompanyDetail.tsx:266, :688, :793 — settingsApi.getDealStages (GET /api/v1/settings/deal-stages); dealsApi.create (POST /api/v1/deals/)
- [ ] CMP-031 — Tech Stack chips, shown only when enrichment found tools — pages/CompanyDetail.tsx:742 — (client-only)
- [ ] CMP-032 — Stakeholder Mix counts: Economic Buyers, Champions, Tech Evaluators, Unclassified — pages/CompanyDetail.tsx:762 — (client-only)

## Import (`/import`)

### Bulk account import (`pages/Import.tsx`, `pages/importProgress.ts`)
- [ ] IMP-001 — The page is reached only from "Bulk Import CSV" on `/companies`; it is not in the sidebar, and its header reads "Account Sourcing" — pages/Companies.tsx:61; components/layout/Layout.tsx:18 — (client-only)
- [ ] IMP-002 — Choose a .csv file — pages/Import.tsx:233 — (client-only)
- [ ] IMP-003 — The CSV is parsed in the browser (quoted fields and "" escapes); it finds the name column (name / company name / company / organization) and the domain column (domain / domain name / website / url / web) — pages/Import.tsx:50 — (client-only)
- [ ] IMP-004 — Chips show the file name, total rows and valid rows (rows with a name or domain); a warning appears when the file has neither column — pages/Import.tsx:259 — (client-only)
- [ ] IMP-005 — Preview the first 8 rows in a table — pages/Import.tsx:280 — (client-only)
- [ ] IMP-006 — Duplicate check against existing accounts by name and domain: duplicate rows get a warning icon and highlight, plus an "N duplicates detected" badge — pages/Import.tsx:131, :284 — companiesApi.checkDuplicates (POST /api/v1/companies/check-duplicates)
- [ ] IMP-007 — "Trigger Bulk API" stays disabled until there is a file with a name or domain column and at least one valid row; errors show inline — pages/Import.tsx:239, :195 — (client-only)
- [ ] IMP-008 — Upload the CSV and see the Bulk Run Result: batch id, Total, Created, Skipped and Failed — pages/Import.tsx:208, :332 — prospectingApi.bulkUpload (POST /api/v1/prospecting/bulk, multipart)
- [ ] IMP-009 — Skipped list: the server now marks every row "already exists" or "not found; add via Account Sourcing" and creates no accounts, so the page is in effect an existence check — pages/Import.tsx:359; app/api/v1/endpoints/prospecting.py:226 — prospectingApi.bulkUpload
- [ ] IMP-010 — Failed-rows list with each row's error — pages/Import.tsx:371 — prospectingApi.bulkUpload
- [ ] IMP-011 — The server rejects non-.csv files and files with no name/domain rows, with explanatory messages — app/api/v1/endpoints/prospecting.py:203 — prospectingApi.bulkUpload

## Dial (`/dial`)

### Dial bridge page (`pages/Dial.tsx`, `frontend/public/sw.js`)
- [ ] DIA-001 — When a rep dials from a desktop call drawer, their phone gets a push; tapping the notification or its "Call now" action opens `/dial?tel=&name=`, reusing an open CRM window (navigate and focus) or opening a new one — frontend/public/sw.js:57, :79 — pushApi.ringMobile (POST /api/v1/push/contacts/{id}/ring-mobile; called from PRO-115 / PDT-066) (mobile)
- [ ] DIA-002 — The notification stays until dismissed, buzzes again on repeat and is grouped per prospect (tag `ring-<contact>`) — frontend/public/sw.js:45 — (client-only) (mobile)
- [ ] DIA-003 — A notification tapped without a phone number focuses the CRM or opens `/contacts` — frontend/public/sw.js:79, :104 — (client-only) (mobile)
- [ ] DIA-004 — `/dial` works without being signed in (outside ProtectedRoute), so an expired session doesn't block the call — App.tsx:115 — (client-only)
- [ ] DIA-005 — Opens the phone's dialer automatically with `tel:` about 50 ms after load — pages/Dial.tsx:28 — (client-only) (mobile)
- [ ] DIA-006 — Cleans the number: keeps a leading + and digits only, dropping fused type letters such as "m+1…" — pages/Dial.tsx:17 — (client-only)
- [ ] DIA-007 — Shows "Calling <name>", the number, and a large "Call <name>" fallback button for browsers that need a tap — pages/Dial.tsx:63 — (client-only) (mobile)
- [ ] DIA-008 — Error text when the notification had no number or the dialer couldn't open — pages/Dial.tsx:29, :39, :70 — (client-only)

## Marketing inbound and funnel (`/marketing-inbound`, `/marketing-inbound/overall`)

### Marketing Inbound shell (`pages/MarketingInbound.tsx`)
- [ ] MKT-001 — Tabs for Accounts, Prospects and Overall Performance as sub-routes; `/marketing-inbound` opens Accounts, and the old `/marketing-inbound/funnel` redirects to Overall — pages/MarketingInbound.tsx:13, :137; App.tsx:140 — (client-only)
- [ ] MKT-002 — Accounts tab is the Account Sourcing screen scoped to marketing leads (inventoried under ACC-005 to ACC-010) — App.tsx:142 — (see MKT-004)
- [ ] MKT-003 — Prospects tab is the Prospects screen scoped to marketing leads (inventoried under PRO-160 to PRO-166) — App.tsx:143 — (see MKT-004)
- [ ] MKT-004 — Scoping rule: while the URL is under /marketing-inbound, `origin=marketing` is added to contacts list/stats/board/export.csv, account-sourcing companies/summary/export/export-contacts, account-sourcing upload/companies/manual/batches, contacts/import-csv and assignments contacts|companies/by-filter; the server keeps marketing leads out of every other list (calls made with raw fetch skip this, see XC-03) — lib/api/core.ts:104 — (request middleware)
- [ ] MKT-005 — "Import from event tags" button — pages/MarketingInbound.tsx:161 — (client-only) (admin)
- [ ] MKT-006 — See every event tag with its account count and tagged-prospect count, and tick the events that count as marketing — pages/MarketingInbound.tsx:31, :89 — marketingEventMoveApi.options (GET /api/v1/marketing/event-move/options) (admin)
- [ ] MKT-007 — Preview the move (dry run): N accounts and M prospects (including every prospect of those accounts), and how many of the accounts already have a pipeline deal (those deals stay where they are) — pages/MarketingInbound.tsx:39, :99 — marketingEventMoveApi.move dry_run=true (POST /api/v1/marketing/event-move) (admin)
- [ ] MKT-008 — "Move to Marketing Inbound" (enabled only after a non-empty preview): records leave Prospecting and Account Sourcing but keep their assignment, status, notes and history; a toast confirms and the active tab reloads — pages/MarketingInbound.tsx:46, :116, :169 — marketingEventMoveApi.move dry_run=false (POST /api/v1/marketing/event-move) (admin)
- [ ] MKT-009 — "Move all N accounts / M prospects back" to Prospecting and Account Sourcing, after a confirm — pages/MarketingInbound.tsx:58, :108 — marketingEventMoveApi.undo (POST /api/v1/marketing/event-move/undo) (admin)

### Overall Performance (`pages/MarketingFunnel.tsx`)
- [ ] MKT-010 — Pick the date window: 1W, 1M (default), 3M or All — pages/MarketingFunnel.tsx:11, :113 — (client-only)
- [ ] MKT-011 — Stage tiles: MQLs Added, Demo Scheduled, Demo Done, Qualified, POC Agreed, POC WIP, POC Done, Commercial Negotiation, Workshop/MSA and Closed Won; a deal counts the first time it reaches each stage in the window — pages/MarketingFunnel.tsx:126, :74 — marketingApi.overall (GET /api/v1/marketing/overall?days=)
- [ ] MKT-012 — Won Value tile ($) — pages/MarketingFunnel.tsx:149 — marketingApi.overall
- [ ] MKT-013 — Click "MQLs Added" to list the accounts marketing added: account link, channel, added date, SDR/AE — pages/MarketingFunnel.tsx:140, :276 — marketingApi.funnelAccounts step=added (GET /api/v1/marketing/funnel/accounts)
- [ ] MKT-014 — Click a stage tile to open a modal of the marketing deals that reached it: deal link (`/deals/:id`), event chips, AE, SDR, reached on, meeting date and "meeting booked with" — pages/MarketingFunnel.tsx:140, :231, :82 — marketingApi.overallDeals (GET /api/v1/marketing/overall/deals?milestone=&days=)
- [ ] MKT-015 — Export those deals to CSV (Deal, Account, AE, SDR, Reached On, Date of Meeting, Meeting Booked With, Value, Event) — pages/MarketingFunnel.tsx:241, :49 — (client-only CSV)
- [ ] MKT-016 — "By channel / event" table: MQLs, Assigned, Demo scheduled, Demo done, Won and MQL→demo % per channel — pages/MarketingFunnel.tsx:162, :91 — marketingApi.funnel (GET /api/v1/marketing/funnel?days=)
- [ ] MKT-017 — Click any non-zero cell in the channel table to see the accounts behind it — pages/MarketingFunnel.tsx:187, :99 — marketingApi.funnelAccounts step + channel (GET /api/v1/marketing/funnel/accounts)
- [ ] MKT-018 — "Waiting for a demo — oldest first": account link, channel, added date, days waiting (14 or more highlighted), SDR and AE ("Unassigned" when empty) — pages/MarketingFunnel.tsx:202 — marketingApi.funnel

### Marketing channel picker (`components/MarketingChannelSelect.tsx`; Add Prospect and Account Sourcing manual add)
- [ ] MKT-019 — Pick a channel: Google, Meta, Reddit, ChatGPT, Twitter, Bing, Quora, G2 or LinkedIn Ads, Other, or Events — components/MarketingChannelSelect.tsx:37; lib/dealSources.ts:1 — (client-only)
- [ ] MKT-020 — Choosing Events lets you pick an event from the shared editable list (MKT-034) — components/MarketingChannelSelect.tsx:47 — (client-only)
- [ ] MKT-021 — Choosing Other asks for a short description — components/MarketingChannelSelect.tsx:55 — (client-only)
- [ ] MKT-022 — Stored as `google_ads`, `events:<event>` or `other:<text>`; older free-text channels display as Other — components/MarketingChannelSelect.tsx:4 — (client-only)

### Event tags (`components/EventChips.tsx`, `components/EventTagModal.tsx`, `components/EventTagEditor.tsx`)
- [ ] MKT-023 — Event chips in lists: the first N show and the rest collapse to "+N" with the full list on hover; chips matching the active event filter are highlighted; crowded rows use a dark "ink" tone — components/EventChips.tsx:6 — (client-only)
- [ ] MKT-024 — "MQL" chip beside deals marked as Marketing Lead (Sales Analytics lists) — components/EventChips.tsx:78; pages/SalesAnalytics.tsx:502 — (client-only)
- [ ] MKT-025 — "Add to event" modal: type a new event or pick one already used on records (autocomplete), Enter submits; adds the tag without removing existing ones (used by the bulk actions on Prospects and Account Sourcing) — components/EventTagModal.tsx:8, :30 — eventsApi.list (GET /api/v1/events)
- [ ] MKT-026 — On a detail page, add an event with "+ Event"; tagging a prospect also tags its account — components/EventTagEditor.tsx:26, :51, :61 — eventsApi.tag action=add (POST /api/v1/events/tag) (owner/admin)
- [ ] MKT-027 — Remove an event tag with the chip's "x" — components/EventTagEditor.tsx:36, :50 — eventsApi.tag action=remove (POST /api/v1/events/tag) (owner/admin)
- [ ] MKT-028 — Non-owners see the chips read-only (callers pass readOnly from canEditRecord) — components/EventTagEditor.tsx:46; pages/ContactDetail.tsx:183 — (client-only)

### Shared event list (`components/EventListEditor.tsx`, `lib/useEventOptions.ts`; also under PIP in the companion file)
- [ ] MKT-029 — Event dropdown with a pencil button to edit the list; a saved value no longer in the list stays selectable — components/EventListEditor.tsx:139 — (see MKT-034)
- [ ] MKT-030 — "Edit event list" modal: rename events inline — components/EventListEditor.tsx:76 — (saved by MKT-033)
- [ ] MKT-031 — Remove an event from the list (it is only hidden from dropdowns) — components/EventListEditor.tsx:83 — (saved by MKT-033)
- [ ] MKT-032 — Add a new event (button or Enter) — components/EventListEditor.tsx:94 — (saved by MKT-033)
- [ ] MKT-033 — Save the list: at least one event and no case-insensitive duplicates; renames carry through to deals, marketing accounts and prospects that use the old name, and a toast reports how many records were renamed — components/EventListEditor.tsx:27 — eventOptionsApi.save (PUT /api/v1/events/options)
- [ ] MKT-034 — The list is stored on the server and any role can edit it; one shared cache updates every open dropdown at once, and a built-in fallback list is used if loading fails — lib/useEventOptions.ts:5 — eventOptionsApi.list (GET /api/v1/events/options)
- [ ] MKT-035 — "Edit event list" link beside the marketing-source Events field in Pipeline's deal form and the deal drawer — components/EventListEditor.tsx:116; pages/Pipeline.tsx:928; components/deal/DealDetailDrawer.tsx:1902 — (see MKT-033)

## Sequences and outreach (`/sequences` and outreach components)

### Sequences page (`pages/Sequences.tsx`, `pages/sequenceDelay.ts`)
- [ ] SEQ-001 — See every sequence you can use, split into "My Sequences" and "Team Sequences" (shared by others); each row shows step count, active enrollments, owner and Private/Team; the server returns your own plus shared ones, so admins don't see other people's private sequences — pages/Sequences.tsx:400 — sequencesApi.list (GET /api/v1/sequences)
- [ ] SEQ-002 — Open the "New Sequence" builder modal — pages/Sequences.tsx:448 — (client-only)
- [ ] SEQ-003 — Edit a sequence: the builder loads the saved steps first; if they fail to load, saving is disabled and a Retry button appears, so the existing steps can't be wiped — pages/Sequences.tsx:434, :192, :336 — sequencesApi.getSteps (GET /api/v1/sequences/{id}/steps) (owner/admin)
- [ ] SEQ-004 — Delete a sequence after a confirm; if it ever had an enrollment, the server refuses (409) and its message shows in an alert — pages/Sequences.tsx:408 — sequencesApi.remove (DELETE /api/v1/sequences/{id}) (owner/admin)
- [ ] SEQ-005 — Give the sequence a name (required) — pages/Sequences.tsx:314 — (client-only)
- [ ] SEQ-006 — Set visibility to Private or Team (Team = shared with everyone) — pages/Sequences.tsx:319 — (client-only)
- [ ] SEQ-007 — Add a step; a new step defaults to Email, Manual, delay 0, and the delay must be raised above 0 before saving — pages/Sequences.tsx:364, :16 — (client-only)
- [ ] SEQ-008 — Remove a step — pages/Sequences.tsx:69, :231 — (client-only)
- [ ] SEQ-009 — Reorder steps by dragging the grip handle (5 px activation distance; touch-friendly) — pages/Sequences.tsx:55, :236 — (client-only)
- [ ] SEQ-010 — Choose each step's channel: Email, Call or LinkedIn — pages/Sequences.tsx:81 — (client-only)
- [ ] SEQ-011 — Set each step's delay ("Send first/next message in") as an amount plus Days, Hours or Min; stored as minutes; when editing, the largest unit that divides evenly is shown, and switching the unit keeps the number on screen — pages/Sequences.tsx:90, :223; pages/sequenceDelay.ts:10 — (client-only)
- [ ] SEQ-012 — For an email step, choose the category: Manual (the rep sends it) or Instantly — pages/Sequences.tsx:114 — (client-only)
- [ ] SEQ-013 — For an Instantly email step, pick the Instantly campaign from the live campaign list — pages/Sequences.tsx:127, :189 — outreachApi.listInstantlyCampaigns (GET /api/v1/outreach/instantly/campaigns)
- [ ] SEQ-014 — For a LinkedIn step, choose the category: DM, Follow up or In-mail — pages/Sequences.tsx:140 — (client-only)
- [ ] SEQ-015 — Validation before saving, shown inline: name required, at least one step, every delay above 0, email category set, Instantly campaign picked, LinkedIn category set — pages/Sequences.tsx:247 — (client-only)
- [ ] SEQ-016 — Save a sequence (create, or fully replace name, visibility and steps); the server updates steps in place so open step tasks keep their link, closes open tasks on removed trailing steps and retitles open step tasks — pages/Sequences.tsx:288 — sequencesApi.create (POST /api/v1/sequences) / sequencesApi.update (PUT /api/v1/sequences/{id})

### Add to sequence button (`components/AddToSequenceButton.tsx`; prospect detail, account stakeholders, legacy contact page)
- [ ] SEQ-017 — When the prospect is actively enrolled, see "In: <sequence> · Step N/M" instead of the button (a prospect can't be double-enrolled) — components/AddToSequenceButton.tsx:55, :20 — sequencesApi.getContactEnrollment (GET /api/v1/sequences/contacts/{id}/enrollment)
- [ ] SEQ-018 — Open the picker: radio list of usable sequences with step count and a Team tag; with none, "build one from the Sequences tab" — components/AddToSequenceButton.tsx:24, :73 — sequencesApi.list (GET /api/v1/sequences)
- [ ] SEQ-019 — Enroll the prospect: creates the step-1 task in Tasks, due now plus the step's delay; errors shown inline: already enrolled (409), prospect marked DNC/unsubscribed/bounced/booked, or a sequence with no steps — components/AddToSequenceButton.tsx:31 — sequencesApi.enroll (POST /api/v1/sequences/enroll) (owner/admin)
- [ ] SEQ-020 — Remove or switch: take the prospect out of the active sequence after a confirm; the open step task is dismissed — components/AddToSequenceButton.tsx:46 — sequencesApi.unenroll (DELETE /api/v1/sequences/enrollments/{id}) (owner/admin)

### Cadence step actions on Tasks rows (`components/CadenceStepAction.tsx`, rendered at pages/Tasks.tsx:439 and :1119)
- [ ] SEQ-021 — The action button shows only on open sequence tasks that have a prospect and a step type — components/CadenceStepAction.tsx:34 — (client-only)
- [ ] SEQ-022 — On a Call step, "Log call" opens the call disposition drawer (PDT-064) for that prospect; saving completes the step and creates the next step task, due now plus its delay — components/CadenceStepAction.tsx:73, :96 — contactsApi.get (GET /api/v1/contacts/{id}), then the drawer's save with cadence_task_id
- [ ] SEQ-023 — On a LinkedIn step, "Log LinkedIn" opens LogLinkedInDialog preselected from the step's category (DM → Sent, Follow up, In-mail); logging advances the step — components/CadenceStepAction.tsx:78, :13, :99 — contactsApi.get
- [ ] SEQ-024 — On a Manual email step, "Log email" opens the Log email dialog; logging advances the step — components/CadenceStepAction.tsx:83, :112 — contactsApi.get
- [ ] SEQ-025 — On an Instantly email step, "Add to Instantly campaign" adds the prospect as a lead to the step's campaign and the button changes to "Added — waiting on send"; the task completes only when the Instantly webhook confirms the send — components/CadenceStepAction.tsx:88, :55 — sequencesApi.addTaskToInstantly (POST /api/v1/sequences/tasks/{taskId}/instantly-add)

### Log email dialog (`components/LogEmailDialog.tsx`, opened from cadence email tasks)
- [ ] SEQ-026 — Pick what happened: Sent, Replied, No response or Meeting booked, with a hint for each — components/LogEmailDialog.tsx:154, :11 — (client-only)
- [ ] SEQ-027 — Add optional notes — components/LogEmailDialog.tsx:173 — (client-only)
- [ ] SEQ-028 — Open a mail compose window to the prospect (mailto) — components/LogEmailDialog.tsx:128 — (client-only)
- [ ] SEQ-029 — Copy the account's Zippy CC alias (`zippy+<alias>@…`) so the email is attributed to the account — components/LogEmailDialog.tsx:135, :44 — companiesApi.get (GET /api/v1/companies/{id})
- [ ] SEQ-030 — Save the log: records manual_email {status, last_at, count} on the prospect, moves the sequence status by the PRO-108 rule, and passes cadence_task_id so the step advances — components/LogEmailDialog.tsx:60; pages/contacts/ProgressCell.tsx:117 — contactsApi.update (PUT /api/v1/contacts/{id})
- [ ] SEQ-031 — Write a manual "email" activity (event manual_email_logged) to the timeline; a failure here doesn't block the save — components/LogEmailDialog.tsx:81 — activitiesApi.create (POST /api/v1/activities/)

### Gmail reply composer (`components/ReplyComposer.tsx`, opened from the deal drawer's synced email threads)
- [ ] SEQ-032 — Reply to a synced Gmail message from the deal drawer; the composer opens with To, Cc, a "Re:" subject and the original message quoted — components/ReplyComposer.tsx:36; components/deal/DealDetailDrawer.tsx:2628 — (client-only)
- [ ] SEQ-033 — Edit To, Cc (comma-separated), Subject and Message; To, Subject and Message are required — components/ReplyComposer.tsx:109, :49 — (client-only)
- [ ] SEQ-034 — Send from the rep's connected Gmail in the same thread (thread id, In-Reply-To, References), linked to the deal/contact; the message appears on the timeline and the deal's thread list reloads — components/ReplyComposer.tsx:56; components/deal/DealDetailDrawer.tsx:2792 — personalEmailSyncApi.send (POST /api/v1/personal-email-sync/send)
- [ ] SEQ-035 — On mobile the composer is a full-screen modal with a scrolling body and sticky footer, and it can't be closed while sending — components/ReplyComposer.tsx:78, :84, :145 — (mobile)

### Outreach drawer: per-prospect AI sequence and Instantly launch (`components/outreach/OutreachDrawer.tsx`; from Prospects ⋯ menu, legacy contact page, company detail, inline on the prospect workspace, and the lifecycle drawer)
- [ ] SEQ-036 — Load the prospect's outreach sequence and its steps when the drawer opens; responses for a previously opened prospect are ignored — components/outreach/OutreachDrawer.tsx:189, :245 — outreachApi.getSequenceOptional (GET /api/v1/outreach/contacts/{id}/sequence); outreachApi.getSteps (GET /api/v1/outreach/sequences/{id}/steps)
- [ ] SEQ-037 — Show legacy 3-email sequences (email_1..3) as Day 0/3/7 steps when no step records exist — components/outreach/OutreachDrawer.tsx:254 — (client-only)
- [ ] SEQ-038 — Header: name, persona chip, "Live in Instantly" badge, and title · email — components/outreach/OutreachDrawer.tsx:693, :705 — (client-only)
- [ ] SEQ-039 — "Email" link opens Gmail compose to the prospect — components/outreach/OutreachDrawer.tsx:716 — (client-only)
- [ ] SEQ-040 — Call the prospect from the header phone button through Aircall, or through the page's own call handler when one is given — components/outreach/OutreachDrawer.tsx:731, :343 — window.__aircallDial (AE/SDR/admin or owner)
- [ ] SEQ-041 — Open the prospect's LinkedIn profile from the header — components/outreach/OutreachDrawer.tsx:750 — (client-only)
- [ ] SEQ-042 — With no sequence yet, "Generate Sequence" with AI — components/outreach/OutreachDrawer.tsx:781, :326 — outreachApi.generate (POST /api/v1/outreach/generate/{contactId}) (owner/admin)
- [ ] SEQ-043 — Regenerate the sequence (disabled after launch: "Cannot regenerate after launch") — components/outreach/OutreachDrawer.tsx:807 — outreachApi.generate (owner/admin)
- [ ] SEQ-044 — Status bar: status chip (draft / approved / sent / launched / replied / meeting booked), generated date and launched date — components/outreach/OutreachDrawer.tsx:791, :1400 — (client-only)
- [ ] SEQ-045 — Step timeline strip with each step's channel, label and day, plus sent/replied state — components/outreach/OutreachDrawer.tsx:814, :1342 — (client-only)
- [ ] SEQ-046 — "Campaign managed in Instantly" notice with the campaign ID, shown when the campaign was started directly in Instantly and there are no local steps — components/outreach/OutreachDrawer.tsx:816 — (client-only)
- [ ] SEQ-047 — Switch step tabs to read each touch (Email 1 / Follow-up / Final / Email N / Call N / LinkedIn N, with its day) — components/outreach/OutreachDrawer.tsx:843, :55 — (client-only)
- [ ] SEQ-048 — "Advanced settings" toggle opens the per-prospect timing panel — components/outreach/OutreachDrawer.tsx:877 — (client-only)
- [ ] SEQ-049 — Change a step's channel (Email/Call/LinkedIn) for this prospect only; Call and LinkedIn steps get a default body, LinkedIn using the generated LinkedIn message — components/outreach/OutreachDrawer.tsx:910, :460 — saved by SEQ-053 (owner/admin)
- [ ] SEQ-050 — Change a step's day offset — components/outreach/OutreachDrawer.tsx:933, :445 — saved by SEQ-053 (owner/admin)
- [ ] SEQ-051 — Add a step (copies the last step plus 3 days; cap of 20 steps) — components/outreach/OutreachDrawer.tsx:970, :614 — outreachApi.addStep (POST /api/v1/outreach/sequences/{id}/steps) (owner/admin)
- [ ] SEQ-052 — Remove the last step (at least one must remain) — components/outreach/OutreachDrawer.tsx:950, :643 — outreachApi.deleteStep (DELETE /api/v1/outreach/steps/{id}) (owner/admin)
- [ ] SEQ-053 — "Save timing" saves every step and rejects a step whose day is earlier than the previous one — components/outreach/OutreachDrawer.tsx:986, :485, :493 — outreachApi.updateStep (PATCH /api/v1/outreach/steps/{id}) (owner/admin)
- [ ] SEQ-054 — Timing, channel and content edits lock after launch ("Locked after launch") — components/outreach/OutreachDrawer.tsx:582, :897 — (client-only)
- [ ] SEQ-055 — Edit a step's subject (email only) and body inline, then Save or Cancel; not available after launch — components/outreach/OutreachDrawer.tsx:1029, :539 — outreachApi.updateStep (PATCH /api/v1/outreach/steps/{id}) (owner/admin)
- [ ] SEQ-056 — Editing email steps 1–3 also updates the legacy subject_N/email_N fields on the sequence — components/outreach/OutreachDrawer.tsx:557 — outreachApi.updateSequence (PATCH /api/v1/outreach/sequences/{id})
- [ ] SEQ-057 — Copy the current touch ("Subject: …" plus body) to the clipboard — components/outreach/OutreachDrawer.tsx:1048, :524 — (client-only)
- [ ] SEQ-058 — "Open LinkedIn profile" link on a LinkedIn step — components/outreach/OutreachDrawer.tsx:1062 — (client-only)
- [ ] SEQ-059 — Enter the Instantly sending account in "SENDING FROM" — components/outreach/OutreachDrawer.tsx:1144 — (client-only) (owner/admin)
- [ ] SEQ-060 — Send schedule summary ("Day X → Day Y · Auto-stops on reply · Opens & clicks tracked") — components/outreach/OutreachDrawer.tsx:1169 — (client-only)
- [ ] SEQ-061 — Tick the approval checkbox ("I reviewed the email copy…") before launch; any edit, regenerate or timing change un-ticks it — components/outreach/OutreachDrawer.tsx:1183, :457, :482, :555 — (client-only) (owner/admin)
- [ ] SEQ-062 — "Launch Sequence" needs a sending account, the approval tick and a prospect email (a warning shows when the email is missing); the server creates and activates a per-prospect Instantly campaign, adds the lead and updates the prospect's statuses; it refuses disabled accounts (Not a fit/DND) and prospects with a stop reason — components/outreach/OutreachDrawer.tsx:1206, :352, :584, :1198 — outreachApi.launch (POST /api/v1/outreach/launch/{id}) (owner/admin)
- [ ] SEQ-063 — After launch, the live panel shows "Live in Instantly", the campaign status (active/paused) and the campaign ID — components/outreach/OutreachDrawer.tsx:1073, :1118 — (client-only)
- [ ] SEQ-064 — "Sync" pulls the latest Instantly stats (sent, opens, replies, bounced) and shows them — components/outreach/OutreachDrawer.tsx:1086, :405, :1123 — outreachApi.syncCampaign (POST /api/v1/outreach/sync-campaign/{id}) (owner/admin)
- [ ] SEQ-065 — Pause the Instantly campaign — components/outreach/OutreachDrawer.tsx:1100, :377 — outreachApi.pause (POST /api/v1/outreach/pause/{id}) (owner/admin)
- [ ] SEQ-066 — Resume a paused campaign — components/outreach/OutreachDrawer.tsx:1092, :391 — outreachApi.resume (POST /api/v1/outreach/resume/{id}) (owner/admin)
- [ ] SEQ-067 — "View" opens Instantly's campaigns page — components/outreach/OutreachDrawer.tsx:1108 — (client-only)
- [ ] SEQ-068 — Replies to a launched sequence: auto-loaded, collapsible, with a count badge; each shows sender, date, "Re:" subject and the body (HTML stripped, cut at 500 characters) — components/outreach/OutreachDrawer.tsx:1232, :313, :226 — outreachApi.getReplies (GET /api/v1/outreach/replies/{id})
- [ ] SEQ-069 — Two layouts: inline (embedded on the prospect page, no close button) or slide-over drawer (clicking the backdrop closes it) — components/outreach/OutreachDrawer.tsx:1289, :1319 — (client-only)
- [ ] SEQ-070 — The whole drawer is read-only for anyone who isn't the owner, the assigned SDR or an admin; copy still works — components/outreach/OutreachDrawer.tsx:144 — (owner/admin)

### Sequence lifecycle drawer (`pages/contacts/LifecycleDrawer.tsx`, `pages/contacts/LifecycleStepRow.tsx`; opened from Prospects)
- [ ] SEQ-071 — Open the lifecycle drawer by clicking the Progress cell on a Prospects row; it refetches whenever the list reloads — pages/Contacts.tsx:4166, :1144 — contactsApi.getSequenceLifecycle (GET /api/v1/contacts/{id}/sequence-lifecycle)
- [ ] SEQ-072 — Header: total steps and "day N" since launch, or "not launched" — pages/contacts/LifecycleDrawer.tsx:410 — (client-only)
- [ ] SEQ-073 — Status chip (in progress, replied, booked, stopped, stalled, completed, ready, never launched), plus the Instantly campaign status and launch date — pages/contacts/LifecycleDrawer.tsx:428 — (client-only)
- [ ] SEQ-074 — Engagement stat cards: email opens (with last date), emails sent (with reply count), calls, LinkedIn touches and total activity — pages/contacts/LifecycleDrawer.tsx:449, :355 — activitiesApi.list (GET /api/v1/activities/?contact_id=)
- [ ] SEQ-075 — Issues list (error / warning / info) explaining what is wrong with the sequence — pages/contacts/LifecycleDrawer.tsx:460 — (client-only)
- [ ] SEQ-076 — Per-step rows: channel, day offset, state (sent/opened/clicked/replied/done/overdue/upcoming/skipped/failed), the due date when overdue or upcoming, objective and skip reason — pages/contacts/LifecycleStepRow.tsx:332 — (client-only)
- [ ] SEQ-077 — Email step events: Sent, Opened (×count) with all opens, Clicked (×count) with all clicks, Replied (auto-expanded with AI summary/preview) and Bounced — pages/contacts/LifecycleStepRow.tsx:371 — (client-only)
- [ ] SEQ-078 — Call step event with outcome and notes; LinkedIn step touch with its note — pages/contacts/LifecycleStepRow.tsx:416 — (client-only)
- [ ] SEQ-079 — Expand any event to see from/to/cc, duration, source, event ID, a "Listen" recording link, metadata, AI summary and body/notes; the actor shows as "Manually logged by…", the Aircall agent, the sender or Instantly — pages/contacts/LifecycleStepRow.tsx:109 — (client-only)
- [ ] SEQ-080 — Full activity timeline (newest first) with expandable cards showing the same details — pages/contacts/LifecycleDrawer.tsx:494, :200 — activitiesApi.list (GET /api/v1/activities/?contact_id=)
- [ ] SEQ-081 — For a recorded call: AI disposition and summary with confidence, a collapsible transcript (length and duration), and the recording status or failure reason — pages/contacts/LifecycleDrawer.tsx:108 — callRecordingsApi.get (GET /api/v1/calls/recordings/{id})
- [ ] SEQ-082 — "Open Outreach Sequence" jumps to that prospect's outreach drawer — pages/contacts/LifecycleDrawer.tsx:538; pages/Contacts.tsx:5296 — (client-only)

## Dormant / hidden

Features that exist in code but are switched off, unreachable, or have no UI caller. The rewrite decides per line whether to revive or drop them; none should vanish by accident.

### Prospects
- [ ] PRO-D01 — SDR lock: force SDRs onto "My prospects" (static label instead of the All/Mine toggle on desktop and mobile, the "My prospects" quick view removed, any `owner=all` URL snapped back) — pages/Contacts.tsx:288, :1042, :2679, :3017, :3075 — hidden by `const isSdrLocked = false`
- [ ] PRO-D02 — Angel Mapping tab ("Warm Intro Graph"): hero stats (strong paths at strength 4+, prospects in view, mapped companies), overview cards (Investors, Visible Paths, Accounts, Avg Strength), minimum path-strength filter, coverage snapshot, investor bench with delete (confirm; removes their mappings), company-grouped mapping cards that expand to stakeholder paths with rank and strength, remove mapping, search, and an "Add Angel Investor" modal (name required, role, company) — pages/Contacts.tsx:4513, :2630, :5241, :1255 — angelMappingApi.listMappings / listInvestors / createInvestor / deleteInvestor / deleteMapping (GET/POST/DELETE /api/v1/angel-mapping/...) — unreachable: the tab only shows at `/angel-mapping`, which App.tsx does not route
- [ ] PRO-D03 — Prospects / Angel Mapping tab switcher (ProspectingTabButton, handleTabChange) — pages/contacts/ProspectingTabButton.tsx:3; pages/Contacts.tsx:1265 — imported but never rendered
- [ ] PRO-D04 — Angel-mapping operations with no UI at all: get one investor, update investor, create mapping, update mapping, bulk import mappings — lib/api/workspace.ts:996 — angelMappingApi.getInvestor / updateInvestor / createMapping / updateMapping / bulkImport (POST /api/v1/angel-mapping/import) — no caller
- [ ] PRO-D05 — Discover contacts for a company — lib/api/crm.ts:287 — contactsApi.discover (POST /api/v1/contacts/discover/{companyId}) — no caller
- [ ] PRO-D06 — Enrich a single contact through the generic endpoint (the prospect page uses the account-sourcing re-enrich instead) — lib/api/crm.ts — contactsApi.enrich (POST /api/v1/contacts/{id}/enrich) — no caller
- [ ] PRO-D07 — Dispositions "Contact Poor Fit" and "Redirected to other ICP" are defined with status effects and appear in the call-disposition filter, but the Prospects call drawer's picker omits them; only the recording's AI suggestion can set them — pages/Contacts.tsx:5311; lib/prospectWorkflow.ts:89, :96 — not in the grouped picker
- [ ] PRO-D08 — "Required" table columns (Name, Company, Email, Progress, Action carry `required: true`) — pages/contacts/formatters.ts:10; pages/Contacts.tsx:615 — flag never enforced; Customize table lets any column be hidden
- [ ] PRO-D09 — "Include disabled accounts" list option — lib/api/crm.ts:166 — `include_disabled_accounts=true` is supported by the query builder but never sent; the account-status filter is the only way to see Not a Fit/DND prospects

### Prospect detail
- [ ] PDT-D01 — Saved AI sequence-plan step cards (Day N · channel, objective, angle, CTA) — pages/AccountSourcingContactDetail.tsx:199; pages/accountSourcingContactDetailShared.tsx:289 — `SequenceStepCard` and `planSteps` still computed/imported, never rendered
- [ ] PDT-D02 — Call-queue "Save & next" and "Skip to <next prospect>" in the shared call disposition drawer (the Prospects-list drawer has its own live version, PRO-130) — pages/contacts/CallDispositionDrawer.tsx:52, :1025 — `nextContact` / `onAdvance` props never passed
- [ ] PDT-D03 — Dispositions "Contact Poor Fit" and "Redirected to other ICP" missing from the shared drawer's grouped picker; reachable only through the AI suggestion — pages/contacts/CallDispositionDrawer.tsx:349; lib/prospectWorkflow.ts:89, :96 — not in the picker
- [ ] PDT-D04 — Link a logged LinkedIn touch to a deal (sets the activity's deal_id) — components/LogLinkedInDialog.tsx:27, :74 — `dealId` prop never passed

### Account sourcing and account detail
- [ ] ACC-D01 — Account-sourcing API functions with no UI caller: push an account's prospects to an Instantly campaign, push Recotap deals (the nightly job is the main caller), single batch status, batch companies, unpaginated company list — lib/api/prospecting.ts:593, :607, :610, :701, :802 — accountSourcingApi.pushToInstantly (POST /api/v1/account-sourcing/companies/{id}/push-instantly), recotapPushDeals (POST /api/v1/account-sourcing/recotap/push-deals), batchStatus, batchCompanies, listCompanies — no caller
- [ ] ADT-D01 — "Website Research" section showing the raw website-scrape text (first 4,000 characters) — pages/AccountSourcingCompanyDetail.tsx:2753 — hidden by `SHOW_WEBSITE_RESEARCH = false` (:810)
- [ ] ADT-D02 — "Data Freshness" section with cache timestamps (Website Scrape, Intent Signals, Apollo Company, Apollo Contacts, Committee Coverage, AI Summary) plus an "Apollo Snapshot" of the first 8 fields — pages/AccountSourcingCompanyDetail.tsx:2764 — hidden by `SHOW_DATA_FRESHNESS = false` (:813)
- [ ] ADT-D03 — Committee coverage (score, missing roles, best contacts) — pages/AccountSourcingCompanyDetail.tsx:986 — computed, never rendered (no flag)
- [ ] ADT-D04 — Warm paths, sequence family, open gaps, committee-coverage text, and next steps with sources — pages/AccountSourcingCompanyDetail.tsx:998, :1001, :1041, :1045, :1058, :1132 — computed, never rendered (no flag)
- [ ] ADT-D05 — Stakeholder momentum (best stakeholder, positive and blocked counts, hint text) — pages/AccountSourcingCompanyDetail.tsx:1107 — computed, never rendered (no flag)
- [ ] ADT-D06 — Account editors for disposition, outreach lane and outreach status (the option lists are still imported, and disposition/lane still drive filters and KPI tiles) — pages/AccountSourcingCompanyDetail.tsx:76, :86 — unused imports; no editor renders

### Companies and import
- [ ] CMP-D01 — `/companies` and `/companies/:id` are in no navigation; nothing links to `/companies/:id` (list rows open `/account-sourcing/:id`), so both pages are reachable only by URL or the redirect after deleting from CompanyDetail — App.tsx:132, :136; pages/Companies.tsx:140; pages/CompanyDetail.tsx:361 — live pages without an entry point
- [ ] CMP-D02 — Bulk outreach generation filtered by persona — lib/api/prospecting.ts:65; pages/CompanyDetail.tsx:222 — `persona_filter` has no UI; CompanyDetail always generates for every stakeholder
- [ ] IMP-D01 — Enrichment progress on the Import page ("Enrichment: x/y", 3-second poll that stops when all tasks finish or after 2 consecutive errors, and the "Imported companies are saved…" note) — pages/Import.tsx:24, :344, :383; pages/importProgress.ts:6 — prospectingApi.status (GET /api/v1/prospecting/status/{batchId}); only starts when `created > 0`, which never happens now that the bulk endpoint is a dry run
- [ ] IMP-D02 — Extra import columns (industry/sector, employees, funding stage, country, city, description, revenue/funding) — app/api/v1/endpoints/prospecting.py:49, :139 — still parsed server-side, never stored

### Marketing and sequences
- [ ] MKT-D01 — Cohort funnel chart (MQL → assigned → demo scheduled → demo done → won, with % of previous and % of added, plus prospects added) — pages/MarketingFunnel.tsx:7, :187 — marketingApi.funnel returns the data but the page only uses the step labels for drill-down titles
- [ ] SEQ-D01 — Compose a brand-new (non-reply) Gmail email; the composer titles itself "New email" without a thread — components/ReplyComposer.tsx:97 — the only caller (components/deal/DealDetailDrawer.tsx:2636) always passes a threadId
- [ ] SEQ-D02 — Bulk-add prospects to an Instantly campaign — lib/api/prospecting.ts:60 — outreachApi.bulkAddToInstantlyCampaign (POST /api/v1/outreach/instantly/bulk-add) — no caller
- [ ] SEQ-D03 — Launch one Instantly campaign for a set of prospects — lib/api/prospecting.ts:113 — outreachApi.launchContactsCampaign (POST /api/v1/outreach/launch-contacts) — no caller
- [ ] SEQ-D04 — List an account's per-prospect outreach sequences — lib/api/prospecting.ts:72 — outreachApi.getCompanySequences (GET /api/v1/outreach/company/{id}) — no caller
- [ ] SEQ-D05 — Send a generated outreach email straight from the CRM — lib/api/prospecting.ts:193 — sendApi.sendEmail (POST /api/v1/outreach/send/{sequenceId}) — no caller
- [ ] SEQ-D06 — Check an outreach launch's status — app/api/v1/endpoints/outreach.py:1047 — GET /api/v1/outreach/launch-status/{id} exists on the server with no client function

## Cross-cutting

- [ ] XC-01 — Saved views: Prospects and Account Sourcing keep filters, sort, page and tab in URL params and mirror them to localStorage (`crm.prospecting.filters`, `crm.accountSourcing.filters`, each with a `.marketing` twin under Marketing Inbound); the URL wins and a bare path restores the saved view — lib/filterStorage.ts:5; pages/contacts/useProspectFilters.ts:221; pages/AccountSourcing.tsx:1196
- [ ] XC-02 — Other per-browser state: `crm.contacts.tableColumns` (+ `.actionMovedLeft` migration flag; shared by Prospecting and Marketing Inbound), `crm.aircall.enabled`, `crm.callRecording.consentAcknowledgedAt`, `account-sourcing-dismissed-batches` (not split for Marketing Inbound) — pages/Contacts.tsx:487, :747; pages/contacts/callRecordingConsent.ts:11; pages/AccountSourcing.tsx:1299
- [ ] XC-03 — Marketing Inbound scoping is done in the request helper by URL path (origin=marketing on a fixed list of endpoints); calls made with raw `fetch` skip it: prospect export (all and selected), account exports, filter-wide account assignment, and the Recotap summary isn't in the list; "Clear" on the Prospects tab is not scoped either — lib/api/core.ts:107; lib/api/crm.ts:213; lib/api/prospecting.ts:833; pages/Contacts.tsx:2567
- [ ] XC-04 — No realtime (SSE/WebSocket) on these pages; data refreshes after each action plus polling: account import batches every 8 s (skipped while the tab is hidden), ICP research/re-enrich every 5 s × 18, CompanyDetail enrichment every 1 s × 15, call recordings every 3 s, legacy Import enrichment every 3 s — pages/AccountSourcing.tsx:1696; pages/AccountSourcingCompanyDetail.tsx:949; pages/CompanyDetail.tsx:235; pages/contacts/CallRecordingPanel.tsx:458; pages/Import.tsx:27
- [ ] XC-05 — Stale-response guards: request counters and cancelled flags drop out-of-order list, stats, comment, lifecycle, brief and drawer responses; record pages are keyed by id, so switching records remounts and drops in-flight loads and half-typed drafts — pages/Contacts.tsx:849; pages/AccountSourcing.tsx:1399; pages/ContactDetail.tsx:26; pages/AccountSourcingContactDetail.tsx:75; pages/CompanyDetail.tsx:117; components/outreach/OutreachDrawer.tsx:183
- [ ] XC-06 — Silent reload with scroll restore on Prospects after calls, logs and comments (the table stays mounted and the scroll position is put back) — pages/Contacts.tsx:849, :1534
- [ ] XC-07 — Feedback: toasts (success/info/warning/error; 2 s for quick logs) for most outcomes, but several flows still use native `window.confirm` / `alert` / `prompt`: deletes, bulk research/enrich, Needs Review fixes, merge, Clear Prospecting, missing-company enrichment, Launch to Instantly, sequence delete, invalid LinkedIn URL — lib/ToastContext.tsx; pages/Contacts.tsx:1868; pages/AccountSourcingCompanyDetail.tsx:2150; pages/Sequences.tsx:409
- [ ] XC-08 — Edit gating: `canEditRecord` (record's AE or SDR, or admin/superadmin) disables edit controls in the UI; the server enforces owner-only prospect edits but lets any AE/SDR/admin log a call on any prospect; some inline edits on the Prospects table show for everyone and rely on the server check — lib/recordAccess.ts:4; app/api/v1/endpoints/contacts.py:696
- [ ] XC-09 — Call gating: `canLogCall` (admin/superadmin/AE/SDR, or the record owner) on call buttons outside the Prospects list; delete gating: `canDeleteProspects` (admin, superadmin, AE, SDR) — lib/callAccess.ts:12; lib/recordAccess.ts:7
- [ ] XC-10 — Role-permission flags from Settings (e.g. `prospect_migration` for prospect upload) are read through a short-lived cached fetch — pages/Contacts.tsx:754, :1018; lib/cachedFetch.ts:20
- [ ] XC-11 — Superadmin "view as role" and impersonation change the effective role, so every gate in this file follows the viewed role — lib/AuthContext.tsx:273
- [ ] XC-12 — Teammate pickers use a cached active-user list (60 s TTL, de-duplicated in flight); AE and SDR slots can be held by AE, SDR, admin and agency users — lib/cachedFetch.ts:20; components/AssignDropdown.tsx:50
- [ ] XC-13 — Ownership model: separate AE and SDR slots on accounts and prospects; prospects follow their account's owners; an SDR hand-off resets outreach progress and counters; ownerless accounts inherit an owner from assigned prospects; open sequence step tasks move to the new owner — pages/Contacts.tsx:4974; components/BulkReassignUpload.tsx:137; app/services/sequences.py
- [ ] XC-14 — Status coupling: Meeting Booked / Meeting Done on a prospect also sets the account; Not a Fit / DND on an account hides its prospects from Prospecting by default, pulls them from Instantly and ends their sequences — lib/contactStatusSync.ts:4; pages/AccountSourcingCompanyDetail.tsx:1444
- [ ] XC-15 — Status rules that live only in the browser: call disposition → sequence/prospect status, LinkedIn outcome → sequence status, manual email outcome → sequence status, Account Priority score — lib/prospectWorkflow.ts:147, :159, :176; pages/contacts/ProgressCell.tsx:117; lib/utils.ts:191
- [ ] XC-16 — Filter wire conventions: `__unassigned__`, `__empty__`, `unset`, `not_scored` sentinels; event lists joined with "||"; date filters sent as the local day's start/end in UTC — pages/contacts/formatters.ts:34; pages/contacts/useProspectFilters.ts:96
- [ ] XC-17 — Two activity-logging stacks must both survive (or be merged with the union of their behaviour): the Prospects-list inline call drawer and loggers (Save & next, AI LinkedIn message, WhatsApp, comments) and the shared CallDispositionDrawer / LogLinkedInDialog / LogEmailDialog on detail pages and Tasks — pages/Contacts.tsx:5304; pages/contacts/CallDispositionDrawer.tsx; components/LogLinkedInDialog.tsx; components/LogEmailDialog.tsx
- [ ] XC-18 — Two sequence systems: per-prospect AI outreach with a per-prospect Instantly campaign (OutreachDrawer, /api/v1/outreach/*) and reusable Sequences whose enrollments create Tasks (/sequences, /api/v1/sequences/*) — components/outreach/OutreachDrawer.tsx; pages/Sequences.tsx
- [ ] XC-19 — Server enrollment rules: one active enrollment per prospect (409); each step task is due at completion plus the next step's delay; a log saved with cadence_task_id advances the step (double submit is a no-op); DNC, unsubscribed, bounced, booked, not interested and Instantly events end the enrollment — app/services/sequences.py:133; app/services/disposition_effects.py:102
- [ ] XC-20 — Two event vocabularies: the editable shared event list (event pickers, channel picker) and the events actually tagged on records (filters, "Add to event" autocomplete) — lib/useEventOptions.ts:32; components/EventTagModal.tsx:30
- [ ] XC-21 — Click-to-dial everywhere goes through the global `window.__aircallDial` from the app-root Aircall widget, which only mounts in a browser where the Prospects "Aircall: On" toggle is set — App.tsx:82; components/AircallPhone.tsx:17
- [ ] XC-22 — External links: every Email button opens Gmail compose; WhatsApp uses wa.me; LinkedIn and source links open only for safe URLs ("Link hidden: unsupported URL" otherwise) — lib/utils.ts:144; lib/safeHref.ts; components/SafeLink.tsx
- [ ] XC-23 — Keyboard: Enter saves and Escape cancels inline edits; ⌘/Ctrl+Enter saves notes and comments; Escape closes dialogs and drawers (not while typing) with focus trapped inside; Enter/Space activate KPI tiles; Enter opens stakeholder cards — hooks/useDialog.ts:1; pages/Contacts.tsx:2289
- [ ] XC-24 — Mobile breakpoints: 1080 px (Prospects card list, full-screen call drawers), 760 px (prospect workspace), 768 px (tables become stacked cards), `data-mobile-modal` bottom-sheet modals with sticky footers, and open dialogs hide the bottom nav — index.css:1821, :1993, :2286, :2495; pages/Contacts.tsx:2151
- [ ] XC-25 — Session expiry: a 401 shows an inline "sign in again" prompt while the page and any typed notes stay mounted — lib/api/core.ts:147
- [ ] XC-26 — Pickers and the Companies list fetch every page of large lists rather than a capped first page — lib/api/core.ts:24
- [ ] XC-27 — Deep links used across these pages: `/prospecting?new=prospect`, `/account-sourcing?new=company&name=`, `/pipeline?deal=<id>`, `/dial?tel=&name=`, and filtered Prospects/Account Sourcing URLs — components/layout/Layout.tsx:177; pages/MeetingDetail.tsx:884; frontend/public/sw.js:79
- [ ] XC-28 — Deal stage names shown in timelines and account deal lists use the configured stage labels — components/UnifiedTimeline.tsx:64
- [ ] XC-29 — The Marketing Inbound nav item is hidden for the marketing role (app shell, listed for completeness) — components/layout/Sidebar.tsx:163; components/layout/MobileNav.tsx:70
