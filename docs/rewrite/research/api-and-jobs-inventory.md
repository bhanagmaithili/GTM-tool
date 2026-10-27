# Backend inventory: routes, scheduled jobs and tasks

The parity contract's backend half. Every route, beat entry and Celery task below must have a home in the rewrite (see [../FEATURES.md](../FEATURES.md)).

The tables below were generated at `c044107` by running this from the repo root (it prints Markdown to stdout):

```bash
python3 -I docs/rewrite/tools/api_inventory.py .
```

Re-run it before the rewrite starts. The script parses the source with `ast` and doesn't import or execute the app.

## HTTP routes

Generated from `app/api/v1/endpoints/*.py` by parsing decorators (no code executed). 388 routes in 43 modules.

### `account_sourcing.py` (33 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/account-sourcing/reset/{scope}` | `reset_sourcing_data` (:626) |  |
| POST | `/api/v1/account-sourcing/upload` | `upload_csv` (:1667) | Upload a CSV of target companies. Creates a SourcingBatch, parses rows |
| GET | `/api/v1/account-sourcing/batches/{batch_id}` | `get_batch_status` (:1733) | Poll batch enrichment progress. |
| POST | `/api/v1/account-sourcing/batches/{batch_id}/confirm` | `confirm_batch_enrichment` (:1742) |  |
| POST | `/api/v1/account-sourcing/batches/{batch_id}/cancel` | `cancel_batch_enrichment` (:1762) |  |
| GET | `/api/v1/account-sourcing/batches/{batch_id}/companies` | `get_batch_companies` (:1779) | List companies belonging to a specific sourcing batch. |
| GET | `/api/v1/account-sourcing/companies` | `list_sourced_companies` (:1799) | List sourced companies plus lightweight ClickUp-imported accounts. |
| GET | `/api/v1/account-sourcing/summary` | `get_sourced_company_summary` (:1830) | Counters over the same filtered set the accounts list shows. |
| POST | `/api/v1/account-sourcing/companies/manual` | `create_manual_company` (:1932) |  |
| GET | `/api/v1/account-sourcing/companies/{company_id}` | `get_sourced_company` (:2193) | Get a single sourced company with full enrichment data (including cache). |
| POST | `/api/v1/account-sourcing/recotap/refresh` | `refresh_recotap_signals` (:2216) | Pull live Recotap account signals into recotap_accounts. |
| GET | `/api/v1/account-sourcing/recotap/summary` | `recotap_summary` (:2249) | Journey-stage + engagement counts across sourced accounts — powers the |
| POST | `/api/v1/account-sourcing/recotap/push` | `push_recotap_crm_status` (:2366) | Push Beacon CRM deal-stage status to Recotap (a custom field when configured, |
| POST | `/api/v1/account-sourcing/recotap/push-deals` | `push_recotap_deals` (:2380) | Push Beacon deals to Recotap's ``POST /deals`` (upsert on externalDealId). |
| POST | `/api/v1/account-sourcing/recotap/register-deal-stages` | `register_recotap_deal_stages` (:2398) | Register Beacon's pipeline + stage taxonomy with Recotap (admin, one-time). |
| POST | `/api/v1/account-sourcing/recotap/push-activities` | `push_recotap_activities` (:2409) | Push calls and emails to Recotap so intent can be read against rep effort. |
| PUT | `/api/v1/account-sourcing/companies/{company_id}` | `update_sourced_company` (:2426) | Update sourced company workflow fields like owner, disposition, and rep feedback. |
| POST | `/api/v1/account-sourcing/companies/{company_id}/merge` | `merge_sourced_company` (:2573) | Merge another account into this one (admin). |
| GET | `/api/v1/account-sourcing/data-health` | `get_sourcing_data_health` (:3008) | Admin-only, strictly read-only data-quality report for Account Sourcing. |
| GET | `/api/v1/account-sourcing/export` | `export_sourced_companies` (:3106) | Export sourced companies and preserved source columns as CSV. |
| GET | `/api/v1/account-sourcing/export-contacts` | `export_sourced_contacts` (:3191) |  |
| POST | `/api/v1/account-sourcing/companies/{company_id}/re-enrich` | `re_enrich_company` (:3252) | Re-run the deep TAL / ICP research pipeline for a company. |
| POST | `/api/v1/account-sourcing/companies/bulk-icp-research` | `bulk_icp_research_companies` (:3273) | Queue free ICP research (no Apollo/Hunter credits) for all sourced companies. |
| POST | `/api/v1/account-sourcing/companies/bulk-enrich` | `bulk_enrich_companies` (:3321) | Queue ICP research for all (or unenriched-only) sourced companies. |
| POST | `/api/v1/account-sourcing/companies/{company_id}/icp-research` | `icp_research_company` (:3369) | Run the full ICP intelligence pipeline for a single company. |
| GET | `/api/v1/account-sourcing/companies/{company_id}/contacts` | `get_company_contacts` (:3396) | Get the contacts for a company, scoped to what the caller may see. |
| GET | `/api/v1/account-sourcing/contacts/{contact_id}` | `get_company_contact` (:3448) |  |
| PUT | `/api/v1/account-sourcing/contacts/{contact_id}` | `update_company_contact` (:3459) |  |
| POST | `/api/v1/account-sourcing/companies/{company_id}/notes` | `add_company_note` (:3479) | Append a manual note to the company's activity log. |
| POST | `/api/v1/account-sourcing/contacts/{contact_id}/notes` | `add_contact_note` (:3505) | Append a manual note to a contact stored in the enrichment_data JSON field. |
| POST | `/api/v1/account-sourcing/contacts/{contact_id}/re-enrich` | `re_enrich_contact` (:3535) | Re-enrich a single contact via Apollo + AI persona classification. |
| POST | `/api/v1/account-sourcing/companies/{company_id}/push-instantly` | `push_to_instantly` (:3555) | Push company contacts to an Instantly email campaign. |
| GET | `/api/v1/account-sourcing/batches` | `list_batches` (:3646) | List all sourcing batches. |

### `activities.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/activities/` | `list_activities` (:110) |  |
| GET | `/api/v1/activities/me/calls-today` | `my_calls_today` (:204) |  |
| POST | `/api/v1/activities/` | `create_activity` (:268) |  |
| GET | `/api/v1/activities/{activity_id}` | `get_activity` (:344) |  |
| PUT | `/api/v1/activities/{activity_id}` | `update_activity` (:354) |  |
| DELETE | `/api/v1/activities/{activity_id}` | `delete_activity` (:372) |  |

### `admin_health.py` (1 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/admin/job-health` | `get_job_health` (:43) |  |

### `aircall.py` (5 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/aircall/config` | `get_aircall_config` (:29) | Return the Aircall workspace config needed by the frontend: |
| GET | `/api/v1/aircall/user-by-email` | `get_aircall_user` (:75) | Given a rep's email, return their Aircall user ID. |
| GET | `/api/v1/aircall/availabilities` | `get_availabilities` (:101) | Return availability status for all agents. |
| POST | `/api/v1/aircall/call` | `initiate_call` (:118) | Trigger an outbound call via the Aircall API. |
| POST | `/api/v1/aircall/register-webhook` | `register_webhook` (:144) | Idempotently register the CRM webhook URL with Aircall. |

### `analytics.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/analytics/monthly-funnel-summary` | `monthly_funnel_summary` (:939) |  |
| GET | `/api/v1/analytics/sales-activity-drilldown` | `sales_activity_drilldown` (:968) |  |
| GET | `/api/v1/analytics/sales-dashboard` | `sales_dashboard` (:1859) |  |
| GET | `/api/v1/analytics/meeting-bucket-deals` | `meeting_bucket_deals` (:3981) | Return the individual deals behind each Meetings Booked StatPill. |
| GET | `/api/v1/analytics/pipeline-deals` | `pipeline_deals` (:4197) | Return active-stage deals for a rep (or all reps) for the Pipeline drilldown. |
| GET | `/api/v1/analytics/meeting-booked-from-deals` | `meeting_booked_from_deals` (:4262) | Return deals where meeting was booked from the given channel within the window. |

### `angel_mapping.py` (10 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/angel-mapping/investors` | `list_investors` (:47) | List all angel investors. |
| GET | `/api/v1/angel-mapping/investors/{investor_id}` | `get_investor` (:63) | Get a single angel investor by ID. |
| POST | `/api/v1/angel-mapping/investors` | `create_investor` (:76) | Create a new angel investor profile. |
| PATCH | `/api/v1/angel-mapping/investors/{investor_id}` | `update_investor` (:90) | Update an angel investor profile. |
| DELETE | `/api/v1/angel-mapping/investors/{investor_id}` | `delete_investor` (:116) | Delete an angel investor and all their mappings. |
| GET | `/api/v1/angel-mapping/mappings` | `list_mappings` (:133) | List angel mappings with optional filters. |
| POST | `/api/v1/angel-mapping/mappings` | `create_mapping` (:206) | Create a new angel-to-prospect mapping. |
| PATCH | `/api/v1/angel-mapping/mappings/{mapping_id}` | `update_mapping` (:260) | Update an angel mapping. |
| DELETE | `/api/v1/angel-mapping/mappings/{mapping_id}` | `delete_mapping` (:323) | Delete an angel mapping. |
| POST | `/api/v1/angel-mapping/import` | `bulk_import` (:386) | Bulk import angel mapping data (matches Sheet8 format from the Excel). |

### `assignments.py` (7 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| PATCH | `/api/v1/assignments/company/{company_id}` | `assign_company` (:259) | Admins assign or unassign account owners; shared viewing grants no assignment rights. |
| PATCH | `/api/v1/assignments/contact/{contact_id}` | `assign_contact` (:376) | Assign a contact to a sales rep. Admins can assign anyone; non-admin |
| PATCH | `/api/v1/assignments/bulk-companies` | `bulk_assign_companies` (:483) | Admins assign or unassign account owners; shared viewing grants no assignment rights. |
| PATCH | `/api/v1/assignments/bulk-contacts` | `bulk_assign_contacts` (:553) | Bulk assign multiple contacts to a sales rep. |
| PATCH | `/api/v1/assignments/contacts/by-filter` | `bulk_assign_contacts_by_filter` (:637) | Assign EVERY prospect matching the current filters — the assignment |
| PATCH | `/api/v1/assignments/companies/by-filter` | `bulk_assign_companies_by_filter` (:743) | Admins assign or unassign account owners; shared viewing grants no assignment rights. |
| POST | `/api/v1/assignments/bulk-upload` | `bulk_assign_from_upload` (:881) | Reassign many accounts' AE/SDR from a CSV/XLSX. |

### `auth.py` (11 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/auth/google/login` | `google_login` (:128) | Redirect the user to Google's OAuth consent screen. |
| GET | `/api/v1/auth/google/callback` | `google_callback` (:142) | Handle the OAuth callback from Google. |
| POST | `/api/v1/auth/exchange` | `exchange_login_code` (:322) | Swap the one-time code from the /auth/callback redirect for the JWT. |
| GET | `/api/v1/auth/me` | `get_me` (:352) | Return the currently authenticated user's profile. |
| POST | `/api/v1/auth/impersonate` | `impersonate_user` (:367) | Admin-only: mint a READ-ONLY token that views the CRM as another |
| GET | `/api/v1/auth/users` | `list_users` (:415) | List all users for teammates allowed to manage team permissions. |
| GET | `/api/v1/auth/users/all` | `list_all_users` (:423) | List all active users. Available to any authenticated user (for assignment dropdowns). |
| PATCH | `/api/v1/auth/users/{user_id}` | `update_user` (:432) | Update a user's role or active status. |
| DELETE | `/api/v1/auth/users/{user_id}` | `delete_user` (:491) | Delete a user account from the workspace (admin/team-managers only). |
| POST | `/api/v1/auth/users` | `create_user` (:547) | Create a placeholder CRM user before their first Google sign-in. |
| POST | `/api/v1/auth/users/seed` | `seed_users` (:578) | Bulk-create team members so they can be matched during imports (ClickUp, CSV, etc.). |

### `battlecards.py` (7 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/battlecards/search` | `search_battlecards` (:16) |  |
| GET | `/api/v1/battlecards/` | `list_battlecards` (:21) |  |
| POST | `/api/v1/battlecards/` | `create_battlecard` (:34) |  |
| GET | `/api/v1/battlecards/{battlecard_id}` | `get_battlecard` (:39) |  |
| PUT | `/api/v1/battlecards/{battlecard_id}` | `update_battlecard` (:44) |  |
| DELETE | `/api/v1/battlecards/{battlecard_id}` | `delete_battlecard` (:53) |  |
| POST | `/api/v1/battlecards/seed` | `seed_battlecards` (:60) | Seed default Beacon.li battlecards. Safe to run multiple times. |

### `call_recordings.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/calls/recordings/` | `upload_call_recording` (:74) | Receive a recorded audio blob, persist to /tmp, queue transcription. |
| GET | `/api/v1/calls/recordings/` | `list_call_recordings` (:138) | List recordings for a contact OR a deal, newest first. Used by the call |
| GET | `/api/v1/calls/recordings/{recording_id}` | `get_call_recording` (:163) | Poll a recording's transcription status. |
| PATCH | `/api/v1/calls/recordings/{recording_id}` | `update_call_recording` (:181) | Rep-side corrections. Common case: Whisper misheard a name or |
| DELETE | `/api/v1/calls/recordings/{recording_id}` | `delete_call_recording` (:206) | Soft-delete a recording: it disappears from the lists but the row is |
| POST | `/api/v1/calls/recordings/{recording_id}/retry` | `retry_call_recording` (:224) | Re-queue a failed transcription. Only works if the audio is still |

### `companies.py` (12 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/companies/check-duplicates` | `check_duplicates` (:96) | Given lists of company names and domains from a CSV preview, return which |
| GET | `/api/v1/companies/` | `list_companies` (:131) |  |
| POST | `/api/v1/companies/` | `create_company` (:173) |  |
| GET | `/api/v1/companies/trash` | `list_company_trash` (:219) | Soft-deleted accounts, newest deletion first (admin). |
| GET | `/api/v1/companies/{company_id}/tombstone` | `get_company_tombstone` (:273) | Why a company link dead-ends — for ANY authenticated role. |
| POST | `/api/v1/companies/{company_id}/restore` | `restore_company_endpoint` (:311) | Bring a soft-deleted account back (admin). |
| GET | `/api/v1/companies/{company_id}` | `get_company` (:356) |  |
| PUT | `/api/v1/companies/{company_id}` | `update_company` (:369) |  |
| PATCH | `/api/v1/companies/{company_id}` | `patch_company` (:384) |  |
| DELETE | `/api/v1/companies/{company_id}` | `delete_company` (:398) | SOFT-delete an account (admin). |
| GET | `/api/v1/companies/{company_id}/deals` | `get_company_deals` (:423) |  |
| GET | `/api/v1/companies/{company_id}/timeline` | `get_company_timeline` (:436) | Account-level activity rollup across all of this company's contacts + deals. |

### `contacts.py` (19 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/contacts/export.csv` | `export_contacts_csv` (:278) | Stream every prospect matching the current filters as CSV. |
| GET | `/api/v1/contacts/` | `list_contacts` (:353) | Returns contacts with company_name populated via a single SQL JOIN. |
| GET | `/api/v1/contacts/stats` | `get_contact_stats` (:400) | Engagement KPI counts over EVERY prospect matching the current filters. |
| POST | `/api/v1/contacts/admin/purge-all` | `purge_all_prospects` (:427) | Admin-only: delete every contact and their FK dependents. |
| POST | `/api/v1/contacts/` | `create_contact` (:462) |  |
| GET | `/api/v1/contacts/board` | `contact_board` (:644) | Every prospect the caller may see, as slim cards for the kanban board. |
| GET | `/api/v1/contacts/{contact_id}` | `get_contact` (:687) |  |
| PUT | `/api/v1/contacts/{contact_id}` | `update_contact` (:693) |  |
| DELETE | `/api/v1/contacts/bulk` | `bulk_delete_contacts` (:711) | Delete ALL contacts. Admin only. |
| POST | `/api/v1/contacts/bulk-delete` | `bulk_delete_selected_contacts` (:725) | Hard-delete a specific set of prospects and their dependents. |
| DELETE | `/api/v1/contacts/{contact_id}` | `delete_contact` (:758) |  |
| GET | `/api/v1/contacts/{contact_id}/timeline` | `get_contact_timeline` (:766) | Unified chronological timeline: activities + meetings, newest first. |
| GET | `/api/v1/contacts/{contact_id}/sequence-lifecycle` | `get_sequence_lifecycle` (:778) | Full reconciled cadence for one contact: every step's actual state, |
| POST | `/api/v1/contacts/sequence-lifecycle/summaries` | `post_sequence_lifecycle_summaries` (:798) | Compact per-contact cadence summary for the Prospecting list view. |
| GET | `/api/v1/contacts/{contact_id}/precall-brief` | `get_precall_brief` (:817) | Return the full pre-call brief for a contact. |
| POST | `/api/v1/contacts/{contact_id}/enrich` | `enrich_contact` (:833) |  |
| POST | `/api/v1/contacts/discover/{company_id}` | `discover_contacts` (:870) | DISABLED — prospects are added only by CSV upload on the Account Sourcing or |
| POST | `/api/v1/contacts/import-csv` | `import_contacts_csv` (:916) |  |
| GET | `/api/v1/contacts/{contact_id}/brief` | `get_contact_brief` (:1514) | Generate AI stakeholder brief (Playwright + GPT-4o, 5-20s). Not cached. |

### `crm_imports.py` (2 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/crm-imports/clickup-sales-crm` | `import_clickup_sales_crm` (:28) | Kicks off the ClickUp CRM import as a background Celery task. |
| GET | `/api/v1/crm-imports/status/{task_id}` | `get_import_status` (:61) | Poll this endpoint to check the status of a background CRM import. |

### `custom_demo.py` (8 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/custom-demos/` | `list_demos` (:176) |  |
| POST | `/api/v1/custom-demos/generate-from-file` | `generate_from_file` (:184) | Upload a PDF or DOCX production guide and generate the demo HTML. |
| POST | `/api/v1/custom-demos/generate-from-editor` | `generate_from_editor` (:242) | Submit a scene list built in the in-app editor. |
| POST | `/api/v1/custom-demos/generate-from-brief` | `generate_from_brief` (:271) | Generate demo HTML from a structured company/demo brief. |
| GET | `/api/v1/custom-demos/{demo_id}/status` | `demo_status` (:301) |  |
| GET | `/api/v1/custom-demos/{demo_id}/html` | `demo_html` (:309) | Return the raw HTML content. |
| POST | `/api/v1/custom-demos/{demo_id}/revise` | `revise_demo` (:346) | Revise the generated HTML with a natural-language instruction. |
| DELETE | `/api/v1/custom-demos/{demo_id}` | `delete_demo` (:381) |  |

### `data_room.py` (3 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/data-room/items` | `list_data_room_items` (:62) |  |
| POST | `/api/v1/data-room/items` | `create_data_room_item` (:80) |  |
| DELETE | `/api/v1/data-room/items/{item_id}` | `delete_data_room_item` (:94) |  |

### `deals.py` (27 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/deals/board` | `deal_board` (:271) | Return deals grouped by stage for kanban board display. |
| GET | `/api/v1/deals/board/stream` | `deal_board_stream` (:286) | Server-Sent Events stream of deal-board changes. |
| GET | `/api/v1/deals/` | `list_deals` (:323) |  |
| POST | `/api/v1/deals/backfill-close-reasons` | `backfill_deal_close_reasons` (:375) | Structure historical free-text close reasons onto the enum (admin). |
| GET | `/api/v1/deals/trash` | `list_deal_trash` (:397) | Soft-deleted deals, newest deletion first (admin). |
| POST | `/api/v1/deals/` | `create_deal` (:443) |  |
| POST | `/api/v1/deals/bulk-update` | `bulk_update_deals` (:621) | Apply the same change (stage / owner / tags) to many deals at once. |
| GET | `/api/v1/deals/{deal_id}` | `get_deal` (:736) |  |
| PUT | `/api/v1/deals/{deal_id}` | `update_deal` (:750) |  |
| PATCH | `/api/v1/deals/{deal_id}` | `patch_deal` (:941) | PATCH alias for update_deal — same logic. |
| POST | `/api/v1/deals/{deal_id}/meddpicc/auto-fill` | `auto_fill_meddpicc` (:953) |  |
| PATCH | `/api/v1/deals/{deal_id}/stage` | `move_stage` (:1159) |  |
| GET | `/api/v1/deals/{deal_id}/documents` | `list_deal_documents` (:1229) |  |
| POST | `/api/v1/deals/{deal_id}/documents` | `upload_deal_document` (:1240) |  |
| POST | `/api/v1/deals/{deal_id}/documents/drive` | `link_drive_document` (:1315) | Attach an EXISTING Google Drive file to a deal — a reference only, no |
| GET | `/api/v1/deals/{deal_id}/documents/{document_id}/download` | `download_deal_document` (:1354) |  |
| DELETE | `/api/v1/deals/{deal_id}/documents/{document_id}` | `delete_deal_document` (:1391) |  |
| DELETE | `/api/v1/deals/{deal_id}` | `delete_deal` (:1403) | SOFT-delete a deal (admin). |
| POST | `/api/v1/deals/{deal_id}/restore` | `restore_deal` (:1438) | Bring a soft-deleted deal back onto the board (admin). |
| GET | `/api/v1/deals/{deal_id}/contacts` | `list_deal_contacts` (:1472) |  |
| POST | `/api/v1/deals/{deal_id}/contacts` | `add_deal_contact` (:1479) |  |
| POST | `/api/v1/deals/{deal_id}/contacts/{contact_id}` | `add_deal_contact_by_path` (:1512) | Backward-compatible route used by older clients/tests. |
| DELETE | `/api/v1/deals/{deal_id}/contacts/{contact_id}` | `remove_deal_contact` (:1519) |  |
| GET | `/api/v1/deals/{deal_id}/timeline` | `list_deal_timeline` (:1530) | Unified chronological timeline: activities + meetings, newest first. |
| GET | `/api/v1/deals/{deal_id}/stage-history` | `list_deal_stage_history` (:1542) | Ordered stage transitions for a deal (oldest first), so the UI can show |
| GET | `/api/v1/deals/{deal_id}/activities` | `list_deal_activities` (:1556) |  |
| POST | `/api/v1/deals/{deal_id}/activities` | `add_deal_comment` (:1605) |  |

### `drive.py` (8 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/drive/folders` | `list_drive_folders` (:136) | List Drive folders visible to the current user. |
| GET | `/api/v1/drive/folders/search` | `search_drive_folders` (:171) | Search folders by name (contains match). |
| GET | `/api/v1/drive/folders/{folder_id}/files` | `list_drive_files` (:198) | Files directly inside a folder (not sub-folders) — the second half of |
| POST | `/api/v1/drive/folder/select` | `select_user_folder` (:247) | Save the current user's personal Drive folder selection. |
| POST | `/api/v1/drive/folder/select-admin` | `select_admin_folder` (:275) | Save the admin's shared Drive folder. |
| GET | `/api/v1/drive/folder/current` | `get_current_user_folder` (:318) | Return the folder currently selected by the logged-in user. |
| GET | `/api/v1/drive/folder/admin` | `get_admin_folder` (:335) | Return the admin-selected shared folder (if any). |
| POST | `/api/v1/drive/folder/clear` | `clear_user_folder` (:362) | Clear the current user's folder selection (does not touch admin folder). |

### `email_sync.py` (2 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/email-sync/trigger` | `trigger_email_sync` (:17) | Manually trigger an immediate Gmail inbox sync (queues a Celery task). |
| GET | `/api/v1/email-sync/status` | `email_sync_status` (:31) | Check email sync configuration and last sync time. |

### `enrichment.py` (2 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/enrichment/company/{company_id}` | `trigger_company_enrichment` (:13) | Queue a Celery enrichment task for the given company. |
| GET | `/api/v1/enrichment/task/{task_id}` | `get_task_status` (:39) | Poll Celery task status. |

### `events.py` (4 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/events` | `list_events` (:46) | Every event name currently tagged on any prospect or account. |
| POST | `/api/v1/events/tag` | `tag_event` (:53) |  |
| GET | `/api/v1/events/options` | `get_event_options` (:145) |  |
| PUT | `/api/v1/events/options` | `save_event_options` (:152) |  |

### `execution_tracker.py` (4 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/execution-tracker/items` | `list_execution_items` (:41) |  |
| GET | `/api/v1/execution-tracker/summary` | `execution_tracker_summary` (:71) |  |
| GET | `/api/v1/execution-tracker/items/{entity_type}/{entity_id}/updates` | `get_execution_item_updates` (:99) |  |
| POST | `/api/v1/execution-tracker/updates` | `create_execution_update` (:116) |  |

### `global_search.py` (1 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/search/global` | `global_search` (:72) |  |

### `intelligence.py` (2 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/intelligence/{company_id}` | `get_account_brief` (:32) | Company-level account planning brief: |
| POST | `/api/v1/outreach/send/{sequence_id}` | `send_outreach_email` (:45) | Send one touch of an outreach sequence via Resend. |

### `knowledge.py` (5 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/knowledge/reindex` | `reindex_user_folder` (:176) | Start indexing (or reindexing) the current user's selected Drive folder. |
| POST | `/api/v1/knowledge/reindex-admin` | `reindex_admin_folder` (:189) | Admin-only: start reindexing the shared Beacon Drive folder used by everyone. |
| GET | `/api/v1/knowledge/status` | `index_status` (:202) | Report what's been indexed for the requested scope. |
| POST | `/api/v1/knowledge/reset` | `reset_user_index` (:258) | Wipe every indexed vector + tracker row for this user's scope. |
| POST | `/api/v1/knowledge/reset-admin` | `reset_admin_index` (:268) | Admin-only: clear the shared index. |

### `marketing.py` (8 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/marketing/funnel` | `marketing_funnel` (:131) |  |
| GET | `/api/v1/marketing/funnel/accounts` | `marketing_funnel_accounts` (:224) | The accounts behind one funnel step (drilldown). |
| GET | `/api/v1/marketing/event-move/options` | `event_move_options` (:293) |  |
| POST | `/api/v1/marketing/event-move` | `event_move` (:359) |  |
| POST | `/api/v1/marketing/event-move/undo` | `event_move_undo` (:395) | Put every record moved by "Import from event tags" back where it was. |
| GET | `/api/v1/marketing/overall` | `marketing_overall` (:486) |  |
| GET | `/api/v1/marketing/overall/deals` | `marketing_overall_deals` (:510) | The marketing deals behind one Overall Performance tile. |
| POST | `/api/v1/marketing/prospects/with-account` | `add_prospect_with_new_account` (:555) | Marketing Inbound: the prospect's account isn't in the CRM yet. |

### `meetings.py` (16 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/meetings/` | `list_meetings` (:70) |  |
| GET | `/api/v1/meetings/prep-monitor` | `get_meeting_prep_monitor` (:294) |  |
| POST | `/api/v1/meetings/` | `create_meeting` (:383) |  |
| POST | `/api/v1/meetings/relink-unlinked` | `relink_unlinked` (:429) | Backfill: re-run the live-sync matcher over meetings that were never |
| GET | `/api/v1/meetings/{meeting_id}` | `get_meeting` (:449) |  |
| POST | `/api/v1/meetings/backfill-call-levels` | `backfill_call_levels` (:455) | Classify meetings that have no L1/L2/L3 yet (admin). |
| PUT | `/api/v1/meetings/{meeting_id}/call-level` | `set_meeting_call_level` (:506) | Set the L1/L2/L3 classification for a call (Sales Lifecycle SOP stage 04). |
| GET | `/api/v1/meetings/{meeting_id}/recording-url` | `get_meeting_recording_url` (:551) | Return a freshly-signed recording URL for tldv meetings. |
| PUT | `/api/v1/meetings/{meeting_id}` | `update_meeting` (:591) |  |
| DELETE | `/api/v1/meetings/{meeting_id}` | `delete_meeting` (:610) |  |
| POST | `/api/v1/meetings/{meeting_id}/pre-brief` | `generate_pre_brief` (:617) | Generate AI pre-meeting brief combining company research + attendee profiles. |
| POST | `/api/v1/meetings/{meeting_id}/intelligence` | `run_meeting_intelligence` (:656) | Full pre-meeting intelligence: website scrape, DuckDuckGo news/signals, |
| POST | `/api/v1/meetings/{meeting_id}/demo-strategy` | `generate_demo_strategy` (:680) | GPT-4o Demo Strategy & Story Lineup. Reads cached research_data (if intel |
| POST | `/api/v1/meetings/{meeting_id}/research-more` | `research_more` (:703) | Gap-filling enrichment: detects what's missing in the company's enrichment_cache |
| GET | `/api/v1/meetings/{meeting_id}/research-gaps` | `get_research_gaps` (:727) | Returns a list of data gaps for the meeting's company — what's missing |
| POST | `/api/v1/meetings/{meeting_id}/post-score` | `generate_post_score` (:819) | Score a meeting from raw notes and generate MoM draft. |

### `notifications.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/notifications/` | `list_notifications` (:68) | List the current rep's notifications, newest first. |
| GET | `/api/v1/notifications/unread/count` | `unread_count` (:83) | Cheap polling endpoint for the badge. |
| POST | `/api/v1/notifications/dismiss-all` | `dismiss_all` (:97) | Clear all of the caller's active notifications in one shot — dismiss them |
| POST | `/api/v1/notifications/{notification_id}/read` | `mark_read` (:131) |  |
| POST | `/api/v1/notifications/{notification_id}/dismiss` | `dismiss` (:142) |  |
| POST | `/api/v1/notifications/{notification_id}/accept` | `accept` (:156) | Per-type accept dispatcher. |

### `outreach.py` (20 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/outreach/instantly/campaigns` | `list_instantly_campaigns` (:98) | List Instantly campaigns (for the bulk-start campaign picker). |
| POST | `/api/v1/outreach/instantly/bulk-add` | `bulk_add_to_instantly_campaign` (:125) | Add a selected set of prospects to an EXISTING Instantly campaign. |
| POST | `/api/v1/outreach/generate/{contact_id}` | `generate_contact_sequence` (:276) | Generate a multi-step email cadence + LinkedIn message for a contact. |
| POST | `/api/v1/outreach/bulk/{company_id}` | `generate_bulk_sequences` (:286) | Generate sequences for all contacts at a company (skips existing). |
| GET | `/api/v1/outreach/sequences/{contact_id}` | `get_contact_sequence` (:339) |  |
| GET | `/api/v1/outreach/contacts/{contact_id}/sequence` | `get_contact_sequence_optional` (:350) | Return the contact's sequence when present without logging a 404 in the browser. |
| PATCH | `/api/v1/outreach/sequences/{sequence_id}` | `update_sequence` (:357) |  |
| GET | `/api/v1/outreach/company/{company_id}` | `get_company_sequences` (:370) |  |
| GET | `/api/v1/outreach/sequences/{sequence_id}/steps` | `get_steps` (:405) | Get all steps for a sequence, ordered by step_number. |
| POST | `/api/v1/outreach/sequences/{sequence_id}/steps` | `add_step` (:418) | Add a new step to a sequence (before it's launched to Instantly). |
| PATCH | `/api/v1/outreach/steps/{step_id}` | `update_step` (:441) | Edit a step's content, delay, or variants. |
| DELETE | `/api/v1/outreach/steps/{step_id}` | `delete_step` (:464) | Remove a step from a sequence (before launch only). |
| POST | `/api/v1/outreach/launch/{sequence_id}` | `launch_sequence` (:478) | Launch a sequence to Instantly.ai. |
| POST | `/api/v1/outreach/launch-company/{company_id}` | `launch_company_campaign` (:646) | Create an Instantly campaign and add ALL sequenced contacts for a company. |
| POST | `/api/v1/outreach/launch-contacts` | `launch_contacts_campaign` (:818) | Bulk-launch an Instantly campaign for a hand-picked set of contacts. |
| GET | `/api/v1/outreach/launch-status/{sequence_id}` | `get_launch_status` (:1048) | Fetch live campaign stats from Instantly for a launched sequence. |
| POST | `/api/v1/outreach/pause/{sequence_id}` | `pause_sequence` (:1069) | Pause an active Instantly campaign. |
| POST | `/api/v1/outreach/resume/{sequence_id}` | `resume_sequence` (:1090) | Resume a paused Instantly campaign. |
| GET | `/api/v1/outreach/replies/{sequence_id}` | `get_replies` (:1113) | Fetch reply emails from Instantly Unibox for a launched sequence. |
| POST | `/api/v1/outreach/sync-campaign/{sequence_id}` | `sync_campaign_from_instantly` (:1134) | Pull live campaign stats and lead statuses from Instantly and sync to CRM. |

### `performance.py` (17 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/performance/scorecard` | `get_scorecard` (:134) |  |
| GET | `/api/v1/performance/funnel` | `get_funnel` (:340) |  |
| GET | `/api/v1/performance/funnel-transition-deals` | `get_funnel_transition_deals` (:527) | The exact deals behind a Funnel "Stage conversion" row's Deals count — |
| GET | `/api/v1/performance/spilled-pipeline-deals` | `get_spilled_pipeline_deals` (:614) | The exact deals behind one bar of the Funnel's "Spilled Pipeline" |
| GET | `/api/v1/performance/close-date-buckets` | `get_close_date_buckets` (:745) | Open Deals by Close Date — every live, open deal with a Close Date |
| GET | `/api/v1/performance/close-date-deals` | `get_close_date_deals` (:845) | The exact deals behind one Open Deals by Close Date bar. |
| GET | `/api/v1/performance/deal-health` | `get_deal_health` (:900) |  |
| GET | `/api/v1/performance/pipeline-stage-deals` | `get_pipeline_stage_deals` (:980) | Every live, open deal currently sitting in `stage` — the click-through |
| GET | `/api/v1/performance/pipeline-buckets` | `get_pipeline_buckets` (:1079) |  |
| GET | `/api/v1/performance/leaderboards` | `get_leaderboard` (:1168) |  |
| GET | `/api/v1/performance/incentives` | `get_incentives` (:1213) | Per-SDR SQL leaderboard for the Incentive view. |
| GET | `/api/v1/performance/incentives/deals` | `get_incentive_deals` (:1391) | Deal-level drilldown behind one SDR's Incentive row. |
| PUT | `/api/v1/performance/incentives/targets/{sdr_id}` | `set_incentive_target` (:1570) | Admin-only: set (or clear) one SDR's SQL target for one window. |
| GET | `/api/v1/performance/settings` | `read_settings` (:1628) |  |
| PUT | `/api/v1/performance/settings` | `write_settings` (:1633) |  |
| GET | `/api/v1/performance/reps` | `list_reps` (:1642) |  |
| GET | `/api/v1/performance/pods` | `list_pods` (:1671) | Pod rosters resolved to active user ids. Membership and the AE subset are |

### `personal_email_sync.py` (7 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/personal-email-sync/status` | `get_personal_email_status` (:50) | Return the current user's personal Gmail connection status. |
| GET | `/api/v1/personal-email-sync/connect` | `start_personal_gmail_connect` (:95) | Generate a Google OAuth URL for the current user to connect their personal Gmail. |
| GET | `/api/v1/personal-email-sync/callback` | `personal_gmail_callback` (:110) | OAuth2 callback from Google. Exchanges code for tokens, stores connection, |
| POST | `/api/v1/personal-email-sync/trigger` | `trigger_personal_email_sync` (:188) | Manually trigger an immediate sync for the current user's personal inbox. |
| POST | `/api/v1/personal-email-sync/send` | `send_personal_email` (:210) | Send an email from the current user's connected personal Gmail. |
| POST | `/api/v1/personal-email-sync/disconnect` | `disconnect_personal_email` (:318) | Deactivate ALL of the current user's personal Gmail connections. |
| GET | `/api/v1/personal-email-sync/threads/{deal_id}` | `get_deal_email_threads` (:347) | Return all personal-inbox email activities for a deal, grouped by thread. |

### `prospecting.py` (2 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/prospecting/bulk` | `bulk_prospect` (:193) | Upload a CSV of target companies. Works with Tracxn exports, Apollo |
| GET | `/api/v1/prospecting/status/{batch_id}` | `batch_status` (:264) | Poll enrichment progress for a bulk import batch. |

### `push.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/push/subscriptions` | `list_subscriptions` (:77) | Registered devices for this user, so Settings can verify phone pairing. |
| GET | `/api/v1/push/vapid-public-key` | `get_vapid_public_key` (:86) | Return the public key the browser needs to call pushManager.subscribe. |
| POST | `/api/v1/push/subscribe` | `subscribe` (:99) | Upsert the browser's subscription for the current user. |
| DELETE | `/api/v1/push/subscribe` | `unsubscribe` (:154) |  |
| POST | `/api/v1/push/test` | `send_test_notification` (:175) | Push a test notification to the caller's own registered devices. |
| POST | `/api/v1/push/contacts/{contact_id}/ring-mobile` | `ring_mobile` (:207) | Notify the *calling user's* mobile devices that they're about to call X. |

### `reminders.py` (5 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/reminders/` | `list_reminders` (:50) | List reminders with optional filters. |
| POST | `/api/v1/reminders/` | `create_reminder` (:84) |  |
| POST | `/api/v1/reminders/bulk` | `create_bulk_reminders` (:109) | Set contact follow-up timestamps and reminders in one transaction. |
| PATCH | `/api/v1/reminders/{reminder_id}` | `update_reminder` (:150) |  |
| DELETE | `/api/v1/reminders/{reminder_id}` | `delete_reminder` (:182) |  |

### `sales_reports.py` (6 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/sales-reports/us-pod-call-report` | `preview_us_pod_call_report` (:34) |  |
| POST | `/api/v1/sales-reports/us-pod-call-report/send` | `send_us_pod_call_report` (:54) |  |
| GET | `/api/v1/sales-reports/india-pod-call-report` | `preview_india_pod_call_report` (:77) |  |
| POST | `/api/v1/sales-reports/india-pod-call-report/send` | `send_india_pod_call_report` (:104) |  |
| GET | `/api/v1/sales-reports/weekly-digest` | `preview_weekly_digest` (:131) |  |
| POST | `/api/v1/sales-reports/weekly-digest/send` | `send_weekly_digest` (:158) |  |

### `sales_resources.py` (8 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/resources/upload` | `upload_resource` (:58) | Upload a PDF, DOCX, or TXT file. Text is auto-extracted and stored. |
| POST | `/api/v1/resources/` | `create_resource` (:132) | Create a resource from pasted text content. |
| GET | `/api/v1/resources/` | `list_resources` (:188) | List resources with optional filters, paged in SQL. |
| GET | `/api/v1/resources/for-module/{module}` | `resources_for_module` (:213) | Get resources targeted at a specific AI module (for context injection). |
| GET | `/api/v1/resources/meta/options` | `get_resource_options` (:231) | Return valid categories and modules for the frontend. |
| GET | `/api/v1/resources/{resource_id}` | `get_resource` (:242) |  |
| PUT | `/api/v1/resources/{resource_id}` | `update_resource` (:250) |  |
| DELETE | `/api/v1/resources/{resource_id}` | `delete_resource` (:277) |  |

### `sequences.py` (10 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/sequences` | `list_sequences` (:87) | scope=mine / team / omitted (both, mine first). |
| GET | `/api/v1/sequences/{sequence_id}` | `get_sequence` (:131) |  |
| GET | `/api/v1/sequences/{sequence_id}/steps` | `list_sequence_steps` (:152) |  |
| POST | `/api/v1/sequences` | `create_sequence` (:165) |  |
| PUT | `/api/v1/sequences/{sequence_id}` | `update_sequence` (:189) | Full replace of name/shared/steps. In-flight Enrollments are |
| DELETE | `/api/v1/sequences/{sequence_id}` | `delete_sequence` (:266) | Delete a template that has never been used. |
| POST | `/api/v1/sequences/enroll` | `enroll` (:307) |  |
| GET | `/api/v1/sequences/contacts/{contact_id}/enrollment` | `get_contact_enrollment` (:330) | The contact's current active enrollment, if any — backs the "In: |
| DELETE | `/api/v1/sequences/enrollments/{enrollment_id}` | `unenroll` (:355) |  |
| POST | `/api/v1/sequences/tasks/{task_id}/instantly-add` | `add_task_contact_to_instantly` (:364) | The one-click action for an Instantly-routed Email step's task. |

### `settings.py` (51 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/settings/workspace` | `get_workspace_settings` (:421) | Return a compact snapshot of workspace-level settings. |
| GET | `/api/v1/settings/deal-stages` | `get_deal_stage_settings` (:445) |  |
| PATCH | `/api/v1/settings/deal-stages` | `update_deal_stage_settings` (:451) |  |
| GET | `/api/v1/settings/prospect-stages` | `get_prospect_stage_settings` (:524) |  |
| PATCH | `/api/v1/settings/prospect-stages` | `update_prospect_stage_settings` (:530) |  |
| GET | `/api/v1/settings/clickup-crm` | `get_clickup_crm_settings` (:546) |  |
| PATCH | `/api/v1/settings/clickup-crm` | `update_clickup_crm_settings` (:552) |  |
| GET | `/api/v1/settings/outreach` | `get_outreach_settings` (:628) | Return the global outreach sequence timing defaults. |
| PATCH | `/api/v1/settings/outreach` | `update_outreach_settings` (:645) | Update global outreach step delays. |
| GET | `/api/v1/settings/outreach-content` | `get_outreach_content_settings` (:744) |  |
| PATCH | `/api/v1/settings/outreach-content` | `update_outreach_content_settings` (:751) |  |
| GET | `/api/v1/settings/deal-funnel` | `get_deal_funnel_settings` (:795) |  |
| PATCH | `/api/v1/settings/deal-funnel` | `update_deal_funnel_settings` (:801) |  |
| GET | `/api/v1/settings/pipeline-summary` | `get_pipeline_summary_settings` (:820) |  |
| PATCH | `/api/v1/settings/pipeline-summary` | `update_pipeline_summary_settings` (:826) |  |
| GET | `/api/v1/settings/role-permissions` | `get_role_permissions` (:863) |  |
| PATCH | `/api/v1/settings/role-permissions` | `update_role_permissions` (:869) |  |
| GET | `/api/v1/settings/pre-meeting-automation` | `get_pre_meeting_automation_settings` (:884) |  |
| PATCH | `/api/v1/settings/pre-meeting-automation` | `update_pre_meeting_automation_settings` (:890) |  |
| POST | `/api/v1/settings/pre-meeting-automation/run-now` | `run_pre_meeting_automation_now` (:911) |  |
| GET | `/api/v1/settings/zippy-system-prompt` | `get_zippy_system_prompt` (:923) |  |
| PATCH | `/api/v1/settings/zippy-system-prompt` | `update_zippy_system_prompt` (:934) |  |
| GET | `/api/v1/settings/sync-schedule` | `get_sync_schedule` (:1020) |  |
| PATCH | `/api/v1/settings/sync-schedule` | `update_sync_schedule` (:1026) |  |
| GET | `/api/v1/settings/sales-report` | `get_sales_report_settings` (:1047) |  |
| PATCH | `/api/v1/settings/sales-report` | `update_sales_report_settings` (:1053) |  |
| GET | `/api/v1/settings/sales-report/india` | `get_india_sales_report_settings` (:1063) |  |
| PATCH | `/api/v1/settings/sales-report/india` | `update_india_sales_report_settings` (:1073) |  |
| GET | `/api/v1/settings/weekly-digest` | `get_weekly_digest_settings` (:1093) |  |
| PATCH | `/api/v1/settings/weekly-digest` | `update_weekly_digest_settings` (:1099) |  |
| GET | `/api/v1/settings/team-activity-report` | `get_team_activity_report_settings` (:1125) |  |
| PATCH | `/api/v1/settings/team-activity-report` | `update_team_activity_report_settings` (:1131) |  |
| POST | `/api/v1/settings/team-activity-report/send-test` | `send_test_team_activity_report` (:1155) | Send an on-demand copy of the team activity report to the calling |
| POST | `/api/v1/settings/sync-schedule/tldv-now` | `trigger_tldv_sync_now` (:1176) |  |
| POST | `/api/v1/settings/sync-schedule/tldv-stop` | `stop_tldv_sync` (:1183) |  |
| GET | `/api/v1/settings/prospect-visibility` | `get_prospect_visibility` (:1191) | User ids of non-admins granted 'see all prospects' access (admin only). |
| PUT | `/api/v1/settings/prospect-visibility` | `update_prospect_visibility` (:1198) | Set the full list of non-admins allowed to see ALL prospects (admin only). |
| GET | `/api/v1/settings/deal-visibility` | `get_deal_visibility` (:1214) | User ids of non-admins granted 'see all deals' access (admin only). |
| PUT | `/api/v1/settings/deal-visibility` | `update_deal_visibility` (:1221) | Set the full list of non-admins allowed to see every deal. |
| GET | `/api/v1/settings/sales-analytics-roster` | `get_sales_analytics_roster` (:1233) |  |
| PATCH | `/api/v1/settings/sales-analytics-roster` | `update_sales_analytics_roster` (:1239) |  |
| GET | `/api/v1/settings/email-sync` | `get_gmail_settings` (:1274) |  |
| PATCH | `/api/v1/settings/email-sync` | `update_gmail_settings` (:1279) |  |
| GET | `/api/v1/settings/email-sync/google/connect-url` | `get_gmail_connect_url` (:1292) |  |
| GET | `/api/v1/settings/report-sender` | `get_report_sender_settings` (:1306) |  |
| PATCH | `/api/v1/settings/report-sender` | `update_report_sender_settings` (:1311) |  |
| GET | `/api/v1/settings/report-sender/google/connect-url` | `get_report_sender_connect_url` (:1320) |  |
| GET | `/api/v1/settings/zippy-calendar/google/connect-url` | `get_zippy_calendar_connect_url` (:1334) | Admin-only: get the OAuth URL to connect zippy@beacon.li's calendar. |
| GET | `/api/v1/settings/email-sync/google/callback` | `gmail_callback` (:1346) |  |
| DELETE | `/api/v1/settings/email-sync/google` | `disconnect_gmail` (:1477) |  |
| DELETE | `/api/v1/settings/report-sender/google` | `disconnect_report_sender` (:1489) |  |

### `signals.py` (4 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/signals/company/{company_id}` | `get_company_signals` (:41) |  |
| POST | `/api/v1/signals/company/{company_id}/refresh` | `refresh_company_signals` (:50) | Re-fetch buying signals from Google News RSS. Deduplicates by title. |
| POST | `/api/v1/signals/` | `create_signal` (:89) |  |
| DELETE | `/api/v1/signals/{signal_id}` | `delete_signal` (:100) |  |

### `tasks.py` (9 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/tasks/` | `list_tasks` (:330) |  |
| GET | `/api/v1/tasks/count` | `get_task_count` (:412) | Return the open-task badge count without a workspace-wide repair sweep. |
| GET | `/api/v1/tasks/workspace` | `list_workspace_tasks` (:439) | The Tasks page queue: every open task, plus the most recently updated |
| POST | `/api/v1/tasks/` | `create_task` (:544) |  |
| PATCH | `/api/v1/tasks/{task_id}` | `update_task` (:575) |  |
| POST | `/api/v1/tasks/{task_id}/comments` | `add_task_comment` (:629) |  |
| POST | `/api/v1/tasks/{task_id}/accept` | `accept_task` (:655) |  |
| DELETE | `/api/v1/tasks/{task_id}` | `delete_task` (:675) |  |
| POST | `/api/v1/tasks/admin/dismiss-inactive-deal-tasks` | `dismiss_inactive_deal_tasks` (:698) | Admin-only. Dismisses all open tasks linked to deals that are in a |

### `tldv.py` (3 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/tldv/health` | `tldv_health` (:13) |  |
| POST | `/api/v1/tldv/sync/history` | `tldv_sync_history` (:21) |  |
| POST | `/api/v1/tldv/sync/meeting/{meeting_id}` | `tldv_sync_one_meeting` (:37) |  |

### `webhooks.py` (5 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| POST | `/api/v1/webhooks/instantly` | `instantly_webhook` (:710) | Receive Instantly.ai webhook events and sync them into the CRM. |
| POST | `/api/v1/webhooks/fireflies` | `fireflies_webhook` (:1264) |  |
| POST | `/api/v1/webhooks/tldv` | `tldv_webhook` (:1297) |  |
| POST | `/api/v1/webhooks/aircall` | `aircall_webhook` (:1321) | Receive Aircall webhook events and sync them into the CRM as Activity records. |
| POST | `/api/v1/webhooks/rb2b` | `rb2b_webhook` (:1671) |  |

### `workspace.py` (4 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/workspace/summary` | `workspace_summary` (:516) | Single fast aggregate response for the Sales Workspace landing page. |
| GET | `/api/v1/workspace/alerts` | `workspace_alerts` (:549) | CRM alerts feed — computed from existing model state, no stored alerts table. |
| GET | `/api/v1/workspace/insights` | `workspace_insights` (:559) |  |
| GET | `/api/v1/workspace/stages/{stage}` | `stage_status` (:862) | Per-stage health check — returns ready / needs_action / blocked |

### `zippy.py` (10 routes)

| Method | Path | Handler (line) | Docstring |
|---|---|---|---|
| GET | `/api/v1/zippy/documents/{token}` | `download_document` (:227) | Serve a Zippy-generated document by capability token. |
| POST | `/api/v1/zippy/send` | `send_message` (:282) | Send a user message, run the agent, return the assistant reply. |
| GET | `/api/v1/zippy/conversations` | `list_conversations` (:321) |  |
| GET | `/api/v1/zippy/conversations/{conversation_id}` | `get_conversation` (:371) |  |
| POST | `/api/v1/zippy/conversations/{conversation_id}/archive` | `archive_conversation` (:409) |  |
| PATCH | `/api/v1/zippy/conversations/{conversation_id}` | `update_conversation` (:435) | Rename and/or pin a conversation. Any omitted field is left as-is. |
| DELETE | `/api/v1/zippy/conversations/{conversation_id}` | `delete_conversation` (:481) | Hard-delete a conversation and all of its messages. |
| POST | `/api/v1/zippy/messages/{message_id}/actions/{action_id}/confirm` | `confirm_action` (:546) | Apply a change Zippy proposed — the only way a Zippy write happens. |
| POST | `/api/v1/zippy/messages/{message_id}/actions/{action_id}/cancel` | `cancel_action` (:624) | Dismiss a proposal without applying it. |
| GET | `/api/v1/zippy/companies` | `list_company_names` (:642) | Return the caller's visible company names for fuzzy matching in the Zippy composer. |

## Celery beat schedule (21 entries, `app/celery_app.py`)

| Entry | Task | Schedule |
|---|---|---|
| recalculate-deal-health-daily | `app.tasks.health.recalculate_all_deal_health` | `crontab(hour=2, minute=0)` |
| purge-expired-zippy-documents | `app.tasks.zippy_documents.purge_expired_zippy_documents` | `crontab(hour=3, minute=30)` |
| sync-recotap-daily | `app.tasks.recotap.sync_recotap` | `crontab(hour=4, minute=0)` |
| sync-recotap-full-weekly | `app.tasks.recotap.sync_recotap` | `crontab(hour=4, minute=30, day_of_week=0)` |
| reconcile-recent-deal-tasks | `app.tasks.health.reconcile_recent_deal_tasks` | `crontab(minute='2,17,32,47')` |
| sync-gmail-inbox | `app.tasks.email_sync.sync_gmail_inbox` | `settings.EMAIL_SYNC_INTERVAL_SECONDS` |
| sync-tldv-meetings | `app.tasks.tldv_sync.sync_tldv_meetings` | `300` |
| sync-all-personal-inboxes | `app.tasks.personal_email_sync.sync_all_personal_inboxes` | `600` |
| advance-multichannel-cadence | `app.tasks.cadence_scheduler.advance_multichannel_cadence` | `1800` |
| send-us-pod-call-report-daily | `app.tasks.sales_reports.send_us_pod_call_report` | `crontab(minute='*/15')` |
| send-india-pod-call-report-daily | `app.tasks.sales_reports.send_india_pod_call_report` | `crontab(minute='*/15')` |
| send-weekly-crm-digest | `app.tasks.weekly_digest.send_weekly_digest` | `crontab(minute='*/15')` |
| send-team-activity-report | `app.tasks.team_activity_report.send_team_activity_report` | `crontab(minute='*/15')` |
| sync-instantly-campaigns | `app.tasks.instantly_sync.sync_active_instantly_campaigns` | `900` |
| send-due-pre-meeting-briefs | `app.tasks.pre_meeting_brief.send_due_pre_meeting_briefs` | `1800` |
| send-due-next-step-reminders | `app.tasks.deal_reminders.send_due_next_step_reminders` | `900` |
| send-due-prospect-followup-reminders | `app.tasks.prospect_reminders.send_due_prospect_followup_reminders` | `900` |
| send-due-marketing-assignment-reminders | `app.tasks.marketing_assignment_reminders.send_due_marketing_assignment_reminders` | `300` |
| relink-unlinked-meetings-daily | `app.tasks.meeting_relink.relink_unlinked_meetings_task` | `crontab(hour=3, minute=0)` |
| reap-stuck-call-recordings | `app.tasks.transcribe_call.reap_stuck_call_recordings` | `1800` |
| send-ae-meeting-reminder-daily | `app.tasks.ae_meeting_reminder.send_ae_meeting_reminder` | `crontab(hour=12, minute=30)` |

## Celery tasks (33, `app/tasks/*.py`)

| Module | Task (line) | Docstring |
|---|---|---|
| `ae_meeting_reminder.py` | `send_ae_meeting_reminder` (:456) | Post tomorrow's AE account meetings to the Google Chat space. |
| `cadence_scheduler.py` | `advance_multichannel_cadence` (:368) | Celery entry. Runs periodically (beat schedule). |
| `crm_import.py` | `run_clickup_import` (:22) | Run the full ClickUp CRM import as a background Celery task. |
| `deal_reminders.py` | `send_due_next_step_reminders` (:23) | Notify assigned reps about deals whose next step is due/overdue. |
| `email_sync.py` | `sync_gmail_inbox` (:257) | Poll shared Gmail inbox and log emails as deal activities. |
| `enrichment.py` | `enrich_company_task` (:36) | Enrich a company by ID. Retries once on failure. |
| `enrichment.py` | `enrich_batch_task` (:103) | Process all companies in a sourcing batch through tiered enrichment. |
| `enrichment.py` | `process_sourcing_upload_task` (:121) | Import uploaded workbook rows into account sourcing in the worker. |
| `enrichment.py` | `re_enrich_company_task` (:248) | Re-enrich a single company through the tiered pipeline. |
| `enrichment.py` | `re_enrich_contact_task` (:269) | Re-enrich a single contact. |
| `enrichment.py` | `icp_research_batch_task` (:292) | Run the full ICP intelligence pipeline for all companies in a batch. |
| `enrichment.py` | `icp_research_free_task` (:413) | Run ICP research using only free data sources (no Apollo/Hunter credits). |
| `enrichment.py` | `icp_research_single_task` (:434) | Run ICP intelligence pipeline for a single company. |
| `health.py` | `recalculate_all_deal_health` (:36) | Recalculate health score for every active deal. |
| `health.py` | `reconcile_recent_deal_tasks` (:126) | Refresh a bounded batch of recently active deal tasks so stale system tasks self-heal. |
| `instantly_sync.py` | `sync_active_instantly_campaigns` (:378) | Sync contact statuses for all sequences linked to active Instantly campaigns. |
| `knowledge_indexing.py` | `index_drive_folder` (:91) | Index (or reindex) the Drive folder selected on ``connection_id``. |
| `marketing_assignment_reminders.py` | `send_due_marketing_assignment_reminders` (:18) |  |
| `meeting_relink.py` | `relink_unlinked_meetings_task` (:22) | Re-link unlinked meetings (writes). Returns counts only (no payloads). |
| `personal_email_sync.py` | `sync_personal_inbox` (:57) | Sync one user's personal Gmail inbox. Called per-user. |
| `personal_email_sync.py` | `sync_all_personal_inboxes` (:93) | Beat-scheduled task. Loads all active UserEmailConnection rows and |
| `pre_meeting_brief.py` | `send_due_pre_meeting_briefs` (:28) | Find meetings in the send window and email pre-brief to assigned rep. |
| `prospect_reminders.py` | `send_due_prospect_followup_reminders` (:21) | Notify owning SDRs about prospects whose follow-up is due/overdue. |
| `push.py` | `send_push_notification` (:38) |  |
| `recotap.py` | `sync_recotap` (:110) | Nightly Recotap sync: pull signals, derive CRM stages, push accounts and deals. |
| `sales_reports.py` | `send_us_pod_call_report` (:12) | Send the scheduled US pod call report by email. |
| `sales_reports.py` | `send_india_pod_call_report` (:26) | Send the scheduled India pod call report — same report machinery as the |
| `team_activity_report.py` | `send_team_activity_report` (:13) | Send the scheduled weekly Calls/Email/LinkedIn team activity report. |
| `tldv_sync.py` | `sync_tldv_meetings` (:92) | Sync recent tl;dv meetings into Beacon CRM (incremental, self-throttled). |
| `transcribe_call.py` | `transcribe_call_task` (:51) | Celery sync entrypoint — runs the async pipeline on a fresh loop. |
| `transcribe_call.py` | `reap_stuck_call_recordings` (:343) | Fail recordings abandoned mid-pipeline so the UI stops spinning. |
| `weekly_digest.py` | `send_weekly_digest` (:12) | Send the scheduled weekly CRM activity digest by email. Fires every 15 |
| `zippy_documents.py` | `purge_expired_zippy_documents` (:25) | Delete Zippy documents whose retention window has passed. |
