343 classic routes: 200 rebuilt, 134 nothing, 9 external.

| Module | Rebuilt app | Classic shell | External | Nothing |
|---|---|---|---|---|
| `account_sourcing.py` | 16 |  |  | 17 |
| `activities.py` | 3 |  |  | 3 |
| `admin_health.py` | 1 |  |  |  |
| `analytics.py` | 5 |  |  | 1 |
| `assignments.py` | 5 |  |  | 2 |
| `auth.py` | 9 |  | 1 | 1 |
| `call_recordings.py` | 6 |  |  |  |
| `companies.py` | 7 |  |  | 5 |
| `contacts.py` | 4 |  |  | 14 |
| `custom_demo.py` |  |  |  | 8 |
| `deals.py` | 22 |  |  | 5 |
| `drive.py` | 4 |  |  | 4 |
| `enrichment.py` |  |  |  | 2 |
| `events.py` | 1 |  |  | 3 |
| `global_search.py` | 1 |  |  |  |
| `intelligence.py` | 1 |  |  | 2 |
| `knowledge.py` | 1 |  |  | 4 |
| `knowledge_sources.py` | 1 |  |  |  |
| `marketing.py` | 4 |  |  | 4 |
| `meetings.py` | 13 |  |  | 3 |
| `notifications.py` | 6 |  |  |  |
| `outreach.py` | 14 |  |  | 6 |
| `performance.py` | 12 |  |  | 2 |
| `personal_email_sync.py` | 5 |  | 1 | 1 |
| `prospecting.py` |  |  |  | 2 |
| `push.py` | 6 |  |  |  |
| `reminders.py` | 3 |  |  | 2 |
| `sales_reports.py` | 1 |  |  | 6 |
| `sales_resources.py` |  |  |  | 8 |
| `sequences.py` | 8 |  |  | 2 |
| `settings.py` | 33 |  | 1 | 9 |
| `signals.py` | 1 |  |  | 3 |
| `tasks.py` | 6 |  |  | 3 |
| `tldv.py` |  |  |  | 3 |
| `webhooks.py` |  |  | 5 |  |
| `zippy.py` |  |  | 1 | 9 |
| `zippy_documents.py` | 1 |  |  |  |

### Routes nothing in the app calls

| Module | Method | Path |
|---|---|---|
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/batches/{batch_id}` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/batches/{batch_id}/companies` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/companies` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/summary` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/recotap/summary` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/recotap/push` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/recotap/push-deals` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/recotap/register-deal-stages` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/recotap/push-activities` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/export-contacts` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/companies/{company_id}/re-enrich` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/companies/bulk-icp-research` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/companies/bulk-enrich` |
| `account_sourcing.py` | GET | `/api/v1/account-sourcing/companies/{company_id}/contacts` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/contacts/{contact_id}/notes` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/contacts/{contact_id}/re-enrich` |
| `account_sourcing.py` | POST | `/api/v1/account-sourcing/companies/{company_id}/push-instantly` |
| `activities.py` | GET | `/api/v1/activities/{activity_id}` |
| `activities.py` | PUT | `/api/v1/activities/{activity_id}` |
| `activities.py` | DELETE | `/api/v1/activities/{activity_id}` |
| `analytics.py` | GET | `/api/v1/analytics/monthly-funnel-summary` |
| `assignments.py` | PATCH | `/api/v1/assignments/contacts/by-filter` |
| `assignments.py` | PATCH | `/api/v1/assignments/companies/by-filter` |
| `auth.py` | POST | `/api/v1/auth/users/seed` |
| `companies.py` | POST | `/api/v1/companies/check-duplicates` |
| `companies.py` | GET | `/api/v1/companies/` |
| `companies.py` | POST | `/api/v1/companies/` |
| `companies.py` | GET | `/api/v1/companies/{company_id}/deals` |
| `companies.py` | GET | `/api/v1/companies/{company_id}/timeline` |
| `contacts.py` | GET | `/api/v1/contacts/export.csv` |
| `contacts.py` | GET | `/api/v1/contacts/` |
| `contacts.py` | GET | `/api/v1/contacts/stats` |
| `contacts.py` | POST | `/api/v1/contacts/` |
| `contacts.py` | GET | `/api/v1/contacts/board` |
| `contacts.py` | DELETE | `/api/v1/contacts/bulk` |
| `contacts.py` | GET | `/api/v1/contacts/{contact_id}/timeline` |
| `contacts.py` | GET | `/api/v1/contacts/{contact_id}/sequence-lifecycle` |
| `contacts.py` | POST | `/api/v1/contacts/sequence-lifecycle/summaries` |
| `contacts.py` | GET | `/api/v1/contacts/{contact_id}/precall-brief` |
| `contacts.py` | POST | `/api/v1/contacts/{contact_id}/enrich` |
| `contacts.py` | POST | `/api/v1/contacts/discover/{company_id}` |
| `contacts.py` | POST | `/api/v1/contacts/import-csv` |
| `contacts.py` | GET | `/api/v1/contacts/{contact_id}/brief` |
| `custom_demo.py` | GET | `/api/v1/custom-demos/` |
| `custom_demo.py` | POST | `/api/v1/custom-demos/generate-from-file` |
| `custom_demo.py` | POST | `/api/v1/custom-demos/generate-from-editor` |
| `custom_demo.py` | POST | `/api/v1/custom-demos/generate-from-brief` |
| `custom_demo.py` | GET | `/api/v1/custom-demos/{demo_id}/status` |
| `custom_demo.py` | GET | `/api/v1/custom-demos/{demo_id}/html` |
| `custom_demo.py` | POST | `/api/v1/custom-demos/{demo_id}/revise` |
| `custom_demo.py` | DELETE | `/api/v1/custom-demos/{demo_id}` |
| `deals.py` | GET | `/api/v1/deals/board` |
| `deals.py` | POST | `/api/v1/deals/backfill-close-reasons` |
| `deals.py` | POST | `/api/v1/deals/{deal_id}/meddpicc/auto-fill` |
| `deals.py` | GET | `/api/v1/deals/{deal_id}/timeline` |
| `deals.py` | GET | `/api/v1/deals/{deal_id}/stage-history` |
| `drive.py` | GET | `/api/v1/drive/folders` |
| `drive.py` | GET | `/api/v1/drive/folders/{folder_id}/files` |
| `drive.py` | POST | `/api/v1/drive/folder/select` |
| `drive.py` | POST | `/api/v1/drive/folder/select-admin` |
| `enrichment.py` | POST | `/api/v1/enrichment/company/{company_id}` |
| `enrichment.py` | GET | `/api/v1/enrichment/task/{task_id}` |
| `events.py` | GET | `/api/v1/events` |
| `events.py` | GET | `/api/v1/events/options` |
| `events.py` | PUT | `/api/v1/events/options` |
| `intelligence.py` | GET | `/api/v1/intelligence/{company_id}` |
| `intelligence.py` | POST | `/api/v1/outreach/send/{sequence_id}` |
| `knowledge.py` | POST | `/api/v1/knowledge/reindex` |
| `knowledge.py` | POST | `/api/v1/knowledge/reindex-admin` |
| `knowledge.py` | POST | `/api/v1/knowledge/reset` |
| `knowledge.py` | POST | `/api/v1/knowledge/reset-admin` |
| `marketing.py` | GET | `/api/v1/marketing/funnel` |
| `marketing.py` | GET | `/api/v1/marketing/funnel/accounts` |
| `marketing.py` | GET | `/api/v1/marketing/overall` |
| `marketing.py` | GET | `/api/v1/marketing/overall/deals` |
| `meetings.py` | GET | `/api/v1/meetings/prep-monitor` |
| `meetings.py` | POST | `/api/v1/meetings/relink-unlinked` |
| `meetings.py` | POST | `/api/v1/meetings/backfill-call-levels` |
| `outreach.py` | POST | `/api/v1/outreach/instantly/bulk-add` |
| `outreach.py` | POST | `/api/v1/outreach/bulk/{company_id}` |
| `outreach.py` | GET | `/api/v1/outreach/contacts/{contact_id}/sequence` |
| `outreach.py` | GET | `/api/v1/outreach/company/{company_id}` |
| `outreach.py` | POST | `/api/v1/outreach/launch-contacts` |
| `outreach.py` | GET | `/api/v1/outreach/launch-status/{sequence_id}` |
| `performance.py` | GET | `/api/v1/performance/leaderboards` |
| `performance.py` | GET | `/api/v1/performance/reps` |
| `personal_email_sync.py` | GET | `/api/v1/personal-email-sync/threads/{deal_id}` |
| `prospecting.py` | POST | `/api/v1/prospecting/bulk` |
| `prospecting.py` | GET | `/api/v1/prospecting/status/{batch_id}` |
| `reminders.py` | PATCH | `/api/v1/reminders/{reminder_id}` |
| `reminders.py` | DELETE | `/api/v1/reminders/{reminder_id}` |
| `sales_reports.py` | GET | `/api/v1/sales-reports/us-pod-call-report` |
| `sales_reports.py` | POST | `/api/v1/sales-reports/us-pod-call-report/send` |
| `sales_reports.py` | GET | `/api/v1/sales-reports/india-pod-call-report` |
| `sales_reports.py` | POST | `/api/v1/sales-reports/india-pod-call-report/send` |
| `sales_reports.py` | GET | `/api/v1/sales-reports/weekly-digest` |
| `sales_reports.py` | POST | `/api/v1/sales-reports/weekly-digest/send` |
| `sales_resources.py` | POST | `/api/v1/resources/upload` |
| `sales_resources.py` | POST | `/api/v1/resources/` |
| `sales_resources.py` | GET | `/api/v1/resources/` |
| `sales_resources.py` | GET | `/api/v1/resources/for-module/{module}` |
| `sales_resources.py` | GET | `/api/v1/resources/meta/options` |
| `sales_resources.py` | GET | `/api/v1/resources/{resource_id}` |
| `sales_resources.py` | PUT | `/api/v1/resources/{resource_id}` |
| `sales_resources.py` | DELETE | `/api/v1/resources/{resource_id}` |
| `sequences.py` | GET | `/api/v1/sequences/{sequence_id}/steps` |
| `sequences.py` | GET | `/api/v1/sequences/contacts/{contact_id}/enrollment` |
| `settings.py` | GET | `/api/v1/settings/workspace` |
| `settings.py` | GET | `/api/v1/settings/deal-funnel` |
| `settings.py` | PATCH | `/api/v1/settings/deal-funnel` |
| `settings.py` | GET | `/api/v1/settings/zippy-system-prompt` |
| `settings.py` | PATCH | `/api/v1/settings/zippy-system-prompt` |
| `settings.py` | GET | `/api/v1/settings/prospect-visibility` |
| `settings.py` | PUT | `/api/v1/settings/prospect-visibility` |
| `settings.py` | GET | `/api/v1/settings/deal-visibility` |
| `settings.py` | PUT | `/api/v1/settings/deal-visibility` |
| `signals.py` | GET | `/api/v1/signals/company/{company_id}` |
| `signals.py` | POST | `/api/v1/signals/` |
| `signals.py` | DELETE | `/api/v1/signals/{signal_id}` |
| `tasks.py` | GET | `/api/v1/tasks/count` |
| `tasks.py` | GET | `/api/v1/tasks/workspace` |
| `tasks.py` | POST | `/api/v1/tasks/admin/dismiss-inactive-deal-tasks` |
| `tldv.py` | GET | `/api/v1/tldv/health` |
| `tldv.py` | POST | `/api/v1/tldv/sync/history` |
| `tldv.py` | POST | `/api/v1/tldv/sync/meeting/{meeting_id}` |
| `zippy.py` | POST | `/api/v1/zippy/send` |
| `zippy.py` | GET | `/api/v1/zippy/conversations` |
| `zippy.py` | GET | `/api/v1/zippy/conversations/{conversation_id}` |
| `zippy.py` | POST | `/api/v1/zippy/conversations/{conversation_id}/archive` |
| `zippy.py` | PATCH | `/api/v1/zippy/conversations/{conversation_id}` |
| `zippy.py` | DELETE | `/api/v1/zippy/conversations/{conversation_id}` |
| `zippy.py` | POST | `/api/v1/zippy/messages/{message_id}/actions/{action_id}/confirm` |
| `zippy.py` | POST | `/api/v1/zippy/messages/{message_id}/actions/{action_id}/cancel` |
| `zippy.py` | GET | `/api/v1/zippy/companies` |

### Routes only external senders call

| Module | Method | Path |
|---|---|---|
| `auth.py` | GET | `/api/v1/auth/google/callback` |
| `personal_email_sync.py` | GET | `/api/v1/personal-email-sync/callback` |
| `settings.py` | GET | `/api/v1/settings/email-sync/google/callback` |
| `webhooks.py` | POST | `/api/v1/webhooks/instantly` |
| `webhooks.py` | POST | `/api/v1/webhooks/fireflies` |
| `webhooks.py` | POST | `/api/v1/webhooks/tldv` |
| `webhooks.py` | POST | `/api/v1/webhooks/aircall` |
| `webhooks.py` | POST | `/api/v1/webhooks/rb2b` |
| `zippy.py` | GET | `/api/v1/zippy/documents/{token}` |

### Routes the classic shell still calls

| Module | Method | Path | From |
|---|---|---|---|
