# Feature inventory: shell, pipeline, deals, meetings, tasks, analytics, data room, team, settings

> **Purpose:** part of the rewrite's acceptance checklist. The owner's rule is that every existing feature must exist in the new system (it may work differently). A missed line here is a missed feature, so this list favours completeness over polish.
> **Source:** `frontend/src` on branch `claude/rewrite-plan` (cut from what prod runs), read on 2026-10-26, with backend checks in `app/` where the UI alone didn't explain a rule.
> **Companion:** prospects, accounts and account sourcing, companies, import, dial, marketing inbound and sequences are inventoried separately.

## How to read this

- **Line format:** `- [ ] ID — what the user can do — where it lives — API call`. One line per feature.
- **Paths:** relative to `frontend/src` unless they start with `app/` (backend, repo root), `frontend/` (repo root) or `index.css` (`frontend/src/index.css`).
- **API column:** client function plus HTTP path (`{id}` marks a path parameter). `—` means client-only. `URL ?x` and `localStorage key` mark where state persists.
- **Role tags** (only where the UI gates by role):
  - `(admin)` means admin or superadmin;
  - `(superadmin)`, `(AE/SDR)`, `(marketing)`, `(agency)`, `(dev-only)`;
  - `(perm:<flag>)` is a Settings → Permissions flag: `crm_import`, `prospect_migration`, `manage_team`, `run_pre_meeting_intel`, `manage_reports`;
  - `(owner/admin)` is a record-owner check;
  - `(mobile)` marks phone/tablet-only behaviour.
- **Roles that exist:** superadmin, admin, ae, sdr, marketing, agency.
- **What "admin" means in the UI:**
  - `isAdmin` uses the *effective* role, so it follows "view as role" and "view as person".
  - `isSuperAdmin` uses the real signed-in user.
- **ID prefixes:**
  - `SHL`: shell and global;
  - `CAL`: Aircall softphone;
  - `ZIP`: Zippy and knowledge;
  - `PIP`: pipeline;
  - `DEA`: deal drawer and detail;
  - `MTG`: meetings and pre-meeting;
  - `TSK`: tasks;
  - `ANA`: analytics;
  - `DRM`: data room;
  - `TEAM`: team management;
  - `SET`: settings.
- **Dormant features** use the same prefixes with a `-D` suffix (e.g. `PIP-003-D`) and live in their own section near the end.
- **Shared components are listed once, under one owner:**
  - SearchableCompanySelect, EventListEditor and the shared event list → PIP;
  - TranscriptPreview → MTG;
  - ZippyDocDropdown and KnowledgeSourcePanel → ZIP;
  - DangerZonePanel → SET;
  - RichText* and the Drive pickers → SHL.
- **Cross-references:** other areas point to the owner's ID. A few actions are reachable from two screens, so they appear twice with a "same as" note.

## Counts

| Prefix | Area | Live items | Dormant items (`-D`) |
|---|---|---:|---:|
| SHL | App shell and global | 70 | 6 |
| CAL | Aircall softphone | 9 | 2 |
| ZIP | Zippy assistant and knowledge | 80 | 6 |
| PIP | Pipeline | 101 | 11 |
| DEA | Deals (drawer, detail, pickers) | 95 | 6 |
| MTG | Meetings and pre-meeting | 113 | 9 |
| TSK | Tasks | 63 | 8 |
| ANA | Sales analytics and performance | 110 | 13 |
| DRM | Data room | 10 | 1 |
| TEAM | Team management | 14 | 1 |
| SET | Settings | 122 | 7 |
| **Total** | | **787** | **70** |

## App shell and global

### Routing, boot and app frame (`App.tsx`, `main.tsx`)
- [ ] SHL-001 — Public routes that need no sign-in: `/login`, `/auth/callback`, and `/dial` (the push-notification dial bridge, which works even after the session has expired) — App.tsx:113-118 — —
- [ ] SHL-002 — Signed-in routes inside the app shell: `/pipeline`, `/import`, `/companies`, `/companies/:id`, `/account-sourcing`, `/account-sourcing/:id`, `/account-sourcing/contacts/:id`, `/contacts`, `/prospecting`, `/contacts/:id`, `/sequences`, `/marketing-inbound/{accounts,prospects,overall}`, `/meetings`, `/meetings/manage`, `/meetings/:id`, `/pre-meeting-assistance`, `/deals/:id`, `/sales-analytics`, `/sales-analytics/:tab`, `/tasks`, `/data-room`, `/team`, `/settings` — App.tsx:120-161 — —
- [ ] SHL-003 — Redirects and aliases: `/` → `/pipeline`; `/prospecting` and `/contacts` render the same page; `/meetings` and `/pre-meeting-assistance` render the same page; `/marketing-inbound` → `/marketing-inbound/accounts`; `/marketing-inbound/funnel` → `/marketing-inbound/overall`; `/deals/:id` → `/pipeline?deal=:id` — App.tsx:129-152; pages/DealDetail.tsx:6 — —
- [ ] SHL-004 — Every page loads as its own lazy chunk, with a skeleton placeholder while it downloads — App.tsx:13-55, 111 — —
- [ ] SHL-005 — Forward navigation scrolls to the top; browser Back/Forward keeps the scroll position — App.tsx:57 — —
- [ ] SHL-006 — After a deploy, a tab whose lazy chunk 404s reloads itself once instead of showing an error, at most once per 60 s — main.tsx:20; lib/chunkRecovery.ts:6 — sessionStorage `beacon:stale-chunk-reload`
- [ ] SHL-007 — Installable PWA: web manifest (standalone display, theme colour, icon) and Apple home-screen tags. Installing is required for push on iPhone — frontend/index.html:8-13; frontend/public/manifest.webmanifest — —
- [ ] SHL-008 — The service worker is registered at `/sw.js` on page load. It is used for push only and caches nothing offline; browsers without support skip it — main.tsx:33; frontend/public/sw.js:1 — —

### Sign-in and session (`pages/Login.tsx`, `pages/AuthCallback.tsx`, `lib/AuthContext.tsx`, `lib/authSession.ts`, `ProtectedRoute`, `SessionExpiredPrompt`)
- [ ] SHL-009 — Login page with a single "Continue with Google" button — pages/Login.tsx:92 — authApi.googleLoginUrl (GET /api/v1/auth/google/login)
- [ ] SHL-010 — Login error banner for `?error=` reasons: wrong Google domain, attempt expired or started in another browser, link expired, Google failed, account deactivated, sign-in unavailable, account check failed. Unknown reasons get a generic message — pages/Login.tsx:74; lib/authSession.ts:129 — URL ?error=
- [ ] SHL-011 — Server sign-in rules: only allowed Google domains; deactivated users refused; first sign-in auto-creates the user as SDR, except superadmin list → superadmin, bootstrap emails → admin, and first user on a non-prod database → admin; a browser-bound state cookie blocks login CSRF — app/api/v1/endpoints/auth.py:74, 141, 297 — GET /api/v1/auth/google/callback
- [ ] SHL-012 — `/auth/callback` reads the one-time code from the URL fragment and strips it from the address bar. It swaps the code for a token, waits for the account check, then opens `/pipeline` ("Signing you in..." meanwhile); failures go to `/login?error=…` — pages/AuthCallback.tsx:14; lib/authSession.ts:94 — POST /api/v1/auth/exchange; authApi.me (GET /api/v1/auth/me)
- [ ] SHL-013 — The session token is kept in the browser and sent as a Bearer header on every API request — lib/api/core.ts:73 — localStorage `beacon_token`
- [ ] SHL-014 — Startup session check: a full-screen "Loading..." until `/me` answers, then signed-out users go to `/login`. Offline or 5xx answers retry with backoff (1–15 s) instead of signing out; only 401/403 signs out — components/layout/ProtectedRoute.tsx:5; lib/AuthContext.tsx:92; lib/authSession.ts:21 — authApi.me (GET /api/v1/auth/me)
- [ ] SHL-015 — Session-expired banner. Any 401 re-checks the session; if it really ended, "Session expired — sign in again" appears over the current page, so typed work is kept. "Sign in again" opens Google sign-in in a new tab; the banner can be dismissed — lib/api/core.ts:147; lib/AuthContext.tsx:197, 306; components/SessionExpiredPrompt.tsx:17 — authApi.googleLoginUrl
- [ ] SHL-016 — Cross-tab re-auth: a new token saved by another tab makes this tab re-check. It shows "You're signed in again — retry your last action" for 6 s, or reloads to `/` if a different person is now signed in — lib/AuthContext.tsx:149, 203, 215 — storage event on `beacon_token`
- [ ] SHL-017 — Sign out from the account menu clears the token, any view-as token and the role preview. It is client-side only; there is no server logout call — components/layout/Layout.tsx:403; lib/AuthContext.tsx:232 — —

### Account menu, view as role, view as person (`components/layout/Layout.tsx`)
- [ ] SHL-018 — Account menu button shows the Google avatar (or an initial), first name and an "Admin" badge. The open menu shows name, email and role, with "· viewing" during a role preview — components/layout/Layout.tsx:235-308 — —
- [ ] SHL-019 — View as role: preview the whole UI as Admin, AE, SDR or Marketing. The role swap is client-side only, so real access is unchanged. It persists across reloads, with a floating "Viewing as ROLE · Exit" pill (superadmin) — components/layout/Layout.tsx:328-356, 431; lib/AuthContext.tsx:266-283 — localStorage `beacon_view_as_role`
- [ ] SHL-020 — View as person: search teammates (first 30 shown, yourself excluded) and click View. The server issues a read-only token for that person, the app reloads as them, and the server blocks writes (admin) — components/layout/Layout.tsx:358-400; lib/AuthContext.tsx:250 — authApi.impersonate (POST /api/v1/auth/impersonate); getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all)
- [ ] SHL-021 — While viewing as a person: a floating "Viewing as NAME · read-only" banner with Exit, a notice in the account menu, and a "← Exit — back to NAME" button. Exit restores the admin's own token and reloads (admin) — components/layout/Layout.tsx:309-325, 440; lib/AuthContext.tsx:259 — localStorage `beacon_impersonator_token`
- [ ] SHL-022 — View-as safety rules: if the view-as token dies but the admin's own token works, fall back to the admin silently; if the admin's own token dies, sign out. Role preview and person view can't be on together. The server refuses Gmail, report-sender and Drive connect actions while viewing as someone — lib/authSession.ts:49; lib/AuthContext.tsx:116, 255; app/core/dependencies.py:98 — —

### Top bar (`components/layout/Layout.tsx`)
- [ ] SHL-023 — Page title and subtitle for each route, from a fixed map (fallback "Beacon CRM") — components/layout/Layout.tsx:15, 124 — —
- [ ] SHL-024 — "+ New" quick-create menu: Deal, Prospect, Meeting, Task. Each opens the owning page with its create form (`?new=deal|prospect|meeting|task`); the button shrinks to "+" on phones — components/layout/Layout.tsx:129-215 — URL ?new=
- [ ] SHL-025 — "Quick Search" box with a "Ctrl + K" hint opens global search — components/layout/Layout.tsx:216 — —
- [ ] SHL-026 — Ctrl+K / ⌘K opens global search from any page — components/layout/Layout.tsx:90 — —
- [ ] SHL-027 — Light/dark theme toggle. Dark mode inverts the whole app with a CSS filter, re-inverting images and keeping the sidebar dark. The choice persists — components/layout/Layout.tsx:225; index.css:199 — localStorage `beacon_theme`
- [ ] SHL-028 — The notification bell and the Zippy launcher sit in the shell on every signed-in page (bell: SHL-047 onwards; launcher: ZIP-001) — components/layout/Layout.tsx:116, 234 — —

### Desktop sidebar (`components/layout/Sidebar.tsx`)
- [ ] SHL-029 — Brand header with a collapse/expand button. The collapsed rail shows icons with name tooltips; the state persists — components/layout/Sidebar.tsx:142-156; components/layout/Layout.tsx:59 — localStorage `crm.sidebar.collapsed`
- [ ] SHL-030 — Nav groups: Workspace (Pipeline, Account Sourcing, Prospecting, Sequences, Marketing Inbound) and Insights (Sales Analytics, Meetings, Tasks with the open-task badge from TSK-002, Data Room). Descriptions show as hover tooltips; the active route is highlighted — components/layout/Sidebar.tsx:26-46, 160 — —
- [ ] SHL-031 — The Marketing Inbound entry is hidden from users whose role is marketing, in both the sidebar and the mobile More sheet (marketing) — components/layout/Sidebar.tsx:163; components/layout/MobileNav.tsx:70 — —
- [ ] SHL-032 — Footer links: Settings for everyone; Team for admins and for roles with the manage_team permission (TEAM-001) — components/layout/Sidebar.tsx:187-205 — getCachedRolePermissions (GET /api/v1/settings/role-permissions)
- [ ] SHL-033 — At 1080 px and below, the sidebar is hidden and the bottom nav replaces it (mobile) — index.css:1986, 2107 — —

### Mobile navigation (`components/layout/MobileNav.tsx`)
- [ ] SHL-034 — Bottom nav: Pipeline, Prospects, Meetings, Tasks and More. Prospects also highlights on `/contacts/*`; the bar respects the phone's safe area (mobile) — components/layout/MobileNav.tsx:11, 121 — —
- [ ] SHL-035 — "More" bottom sheet: Search, Account Sourcing, Marketing Inbound, Sequences, Sales Analytics, Data Room, Settings. The More tab highlights on those pages; Esc, the backdrop or × closes it (mobile) — components/layout/MobileNav.tsx:19, 65 — —
- [ ] SHL-036 — The bottom nav hides while any dialog or drawer is open (useDialog sets `<html data-dialog-open>`) and while Zippy is open (mobile) — index.css:2495; hooks/useDialog.ts:58; components/layout/MobileNav.tsx:126 — —
- [ ] SHL-037 — Phone top bar collapses to one row: title only, no subtitle, icon-only New and account buttons (mobile) — index.css:2533 — —
- [ ] SHL-038 — The content area keeps bottom padding for the nav and the Zippy launcher, so the end of a list scrolls clear of both (mobile) — index.css:2512 — —

### Global search (`components/layout/GlobalSearchModal.tsx`)
- [ ] SHL-039 — Command-palette search modal, loaded on first open. The input gets focus and has a clear (×) button and an ESC button; a backdrop click closes the modal — components/layout/GlobalSearchModal.tsx:170, 438, 464 — —
- [ ] SHL-040 — With no query it shows Quick actions: Open Pipeline, Account Sourcing, Prospecting, Sales Analytics, Meetings, Tasks, Settings. While typing they filter by keyword under "Jump to" — components/layout/GlobalSearchModal.tsx:35, 524 — —
- [ ] SHL-041 — Recent searches: the last 6 (case-insensitive de-dup) as chips that re-run the search, with Clear. A search is saved when one of its results is opened — components/layout/GlobalSearchModal.tsx:181-213 — localStorage `beacon.search.recent`
- [ ] SHL-042 — Server search: 120 ms debounce, stale replies ignored, fuzzy-matched across Deals, Accounts, Prospects, Meetings, Tasks and Knowledge with a few hits per type. Results are grouped by type with icons, the matched text highlighted, and subtitle and meta — components/layout/GlobalSearchModal.tsx:232, 244, 137; app/api/v1/endpoints/global_search.py:95 — globalSearchApi.search (GET /api/v1/search/global?q=)
- [ ] SHL-043 — Type chips (All plus one per returned type) narrow the results; a new query resets them to All — components/layout/GlobalSearchModal.tsx:496 — —
- [ ] SHL-044 — Keyboard: ↑/↓ moves the highlight (wraps, kept in view), Enter opens, Esc closes. Mouse hover also moves the highlight; a legend footer explains the keys — components/layout/GlobalSearchModal.tsx:300, 327, 585 — —
- [ ] SHL-045 — Where results go: deal → `/pipeline?deal=`, account → `/account-sourcing/:id`, prospect → `/contacts/:id`, meeting → `/meetings/:id`, task → its deal, prospect or account — app/api/v1/endpoints/global_search.py:308-376 — —
- [ ] SHL-046 — "No matches for …" empty state with search tips, and a "Searching Beacon…" loader — components/layout/GlobalSearchModal.tsx:577 — —

### Notifications bell (`components/layout/NotificationBell.tsx`)
- [ ] SHL-047 — Bell with a red unread badge (caps at 99+). The count is polled every 45 s while the tab is visible and again when the tab regains focus — components/layout/NotificationBell.tsx:19, 35, 62 — notificationsApi.unreadCount (GET /api/v1/notifications/unread/count)
- [ ] SHL-048 — Popover with the 30 latest notifications (title, body, relative time, "· accepted"). The header reads "N unread" or "All clear"; loading, error and "You're all caught up" states; an outside click closes it — components/layout/NotificationBell.tsx:46, 227 — notificationsApi.list (GET /api/v1/notifications/?limit=30)
- [ ] SHL-049 — An unread row is marked read automatically after 1.2 s on screen — components/layout/NotificationBell.tsx:325, 104 — notificationsApi.markRead (POST /api/v1/notifications/{id}/read)
- [ ] SHL-050 — Click a row (or press Enter/Space on it) to open its record: prospect → `/contacts/:id`, deal → `/pipeline?deal=`, otherwise a URL from the payload — components/layout/NotificationBell.tsx:146 — —
- [ ] SHL-051 — Dismiss one notification — components/layout/NotificationBell.tsx:118 — notificationsApi.dismiss (POST /api/v1/notifications/{id}/dismiss)
- [ ] SHL-052 — "Clear all" dismisses every notification — components/layout/NotificationBell.tsx:131, 258 — notificationsApi.dismissAll (POST /api/v1/notifications/dismiss-all)
- [ ] SHL-053 — On a meeting-booked suggestion, "Create deal" creates a deal from the suggested fields and jumps to it. If a deal already exists, the button reads "Open deal" — components/layout/NotificationBell.tsx:166, 338 — notificationsApi.accept (POST /api/v1/notifications/{id}/accept)
- [ ] SHL-054 — Notification kinds the server raises, de-duplicated per user: positive Instantly reply or meeting-booked call outcome (suggests a deal); prospects or accounts added (to admins and the owner); deal next step due; prospect follow-up due; Marketing Inbound account untouched for 24 h; CC'd email with no matching deal — app/models/notification.py:16; app/tasks/email_sync.py:216; app/services/deal_reminders.py:60; app/services/prospect_reminders.py:63; app/services/marketing_assignment_reminders.py:262 — (server producers)
- [ ] SHL-055 — Every bell notification is also sent as a queued web push to the user's registered devices — app/services/notifications.py:87; app/tasks/push.py:31 — —

### Web push and the dial bridge (`lib/push.ts`, `frontend/public/sw.js`, `pages/Dial.tsx`)
- [ ] SHL-056 — Turn on push for this device (used by Settings → Notifications, SET-096): check support; on iPhone require Beacon on the Home Screen first; ask permission; fetch the VAPID key; create the browser subscription; register it with the server (user agent saved) — lib/push.ts:126 — pushApi.getVapidPublicKey (GET /api/v1/push/vapid-public-key); pushApi.subscribe (POST /api/v1/push/subscribe)
- [ ] SHL-057 — Push state check: supported, server configured, permission, subscribed, and whether this device is still paired with this CRM account ("Tap Enable to reconnect"). The wait for the service worker is capped at 10 s — lib/push.ts:92 — pushApi.listSubscriptions (GET /api/v1/push/subscriptions)
- [ ] SHL-058 — Turning push off removes the server registration and the browser subscription — lib/push.ts:200 — pushApi.unsubscribe (DELETE /api/v1/push/subscribe)
- [ ] SHL-059 — The service worker shows each push with title, body and logo. It stays until tapped, re-alerts for the same prospect, and offers "Call now" when it carries a phone number — frontend/public/sw.js:25 — —
- [ ] SHL-060 — Tapping a call push opens `/dial?tel=&name=` in an open CRM window, or a new one. Other pushes focus the CRM or open `/contacts` — frontend/public/sw.js:64 — —
- [ ] SHL-061 — `/dial` bridge page (no sign-in needed): cleans the number and hands it to the phone's dialer, with a "Call" fallback button and a "no phone number" error. Also listed in the prospects inventory — pages/Dial.tsx:13; App.tsx:118 — —
- [ ] SHL-062 — "Ring my mobile": with the Aircall dialer off, desktop Call pushes the number to the rep's phone. Triggered from Prospecting and the call drawer (prospects inventory) — lib/api/integrations.ts:23 — pushApi.ringMobile (POST /api/v1/push/contacts/{contactId}/ring-mobile)

### Error boundaries (`components/ErrorBoundary.tsx`)
- [ ] SHL-063 — App-level crash screen: "Something went wrong" with Reload — components/ErrorBoundary.tsx:103; App.tsx:105 — —
- [ ] SHL-064 — Page-level crash card: "This page hit an error" with Try again and Reload. It renders inside the shell, so navigation keeps working, and clears when the route changes — components/ErrorBoundary.tsx:67; App.tsx:71 — —

### Shared editors and Drive pickers (`RichText*`, `DriveFolderPicker`, `DriveFilePicker`)
- [ ] SHL-065 — Rich-text note field, used for the deal description and qualification criteria. It shows the cleaned note under an inactive toolbar and loads the real editor on first click or focus; legacy plain-text notes are converted — components/RichTextField.tsx:47; components/richText.ts:30 — —
- [ ] SHL-066 — Editor toolbar: bold, italic, strikethrough, inline code, heading, bulleted and numbered lists, quote, link (prompts for a URL; blank removes it), undo and redo. URLs auto-link and open in a new tab; placeholder text shows when empty — components/RichTextEditor.tsx:100-195, 225 — —
- [ ] SHL-067 — Notes save on blur only, as cleaned HTML ("" when empty). An unchanged note is not saved again — components/RichTextEditor.tsx:245; components/richText.ts:44 — —
- [ ] SHL-068 — Stored note HTML is cleaned (DOMPurify) before it is shown: scripts, styles, iframes and event attributes are removed — components/richText.ts:9 — —
- [ ] SHL-069 — Drive folder picker modal: My Drive breadcrumbs; open a sub-folder by double-click or ›; select a folder; search folders by name with Enter; loading, empty and error states; a per-use title and a "Use this folder" button — components/DriveFolderPicker.tsx:40 — driveApi.listFolders (GET /api/v1/drive/folders?parent_id=); driveApi.searchFolders (GET /api/v1/drive/folders/search?q=)
- [ ] SHL-070 — Drive file picker modal (deal Documents → Add from Drive): breadcrumbs, folders to open, and files with sizes (the root lists folders only). Select one file, then "Attach file"; inline errors when Drive isn't connected — components/DriveFilePicker.tsx:46 — driveApi.listFolders; driveApi.listFilesInFolder (GET /api/v1/drive/folders/{id}/files)

## Aircall softphone

### Global softphone (`components/AircallPhone.tsx`, mounted from `App.tsx`)
- [ ] CAL-001 — The softphone is opt-in per browser, using the Aircall toggle on Prospecting (prospects inventory). The setting is stored locally and broadcast app-wide, so the lazy-loaded panel then appears on every page — App.tsx:80-101; pages/Contacts.tsx:747 — localStorage `crm.aircall.enabled`; window event `crm:aircall:toggle`
- [ ] CAL-002 — The Aircall Everywhere workspace is embedded in the panel, and the rep signs into Aircall there. Status reads "Loading workspace…" or "Ready for calls"; if the SDK fails to start, the widget hides and the CRM carries on — components/AircallPhone.tsx:105, 329, 341 — Aircall Everywhere SDK (iframe)
- [ ] CAL-003 — Floating "Aircall" pill while the panel is closed: a status line, a phone icon that reflects the call state, and a red pulse during a call. Clicking it opens the panel — components/AircallPhone.tsx:349 — —
- [ ] CAL-004 — Drag the pill or the panel header anywhere; a 3 px move counts as a drag, not a click. The position persists across reloads and is clamped to the window on resize — components/AircallPhone.tsx:260-314, 456 — localStorage `crm.aircall.offset`
- [ ] CAL-005 — Panel header: the contact name or number during a call, a coloured status dot and label (Ringing…, an mm:ss timer, Call ended), and Minimise/Expand and Close buttons. The panel height is capped to the screen — components/AircallPhone.tsx:426-507 — —
- [ ] CAL-006 — Click-to-call from anywhere with `window.__aircallDial(number, name)`. It opens the panel and dials once the agent is logged in, retrying for about 6 s; it never dials twice, a newer click cancels older retries, and on failure the panel stays open for a manual dial. Called from the pipeline prospect drawer, prospect pages, the call drawer, the outreach drawer and Zippy "call X" (ZIP-055) — components/AircallPhone.tsx:184-249 — Aircall SDK `dial_number`
- [ ] CAL-007 — An incoming call opens the panel automatically, showing the caller's number or name in a ringing state. Answering starts the timer; declined or disconnected calls end — components/AircallPhone.tsx:127, 161 — —
- [ ] CAL-008 — When a call ends, a bar reads "Call ended · mm:ss · Auto-logged in CRM" and the panel minimises after 3 s. A new call within those 3 s isn't reset — components/AircallPhone.tsx:88, 171, 530 — —
- [ ] CAL-009 — The server logs each call from Aircall webhooks: an activity with outcome and recording on the matched prospect or deal, enriched with Aircall conversation intelligence (summary, topics, transcript, action items, sentiment) — app/api/v1/endpoints/webhooks.py:1320, 557 — POST /api/v1/webhooks/aircall (inbound webhook)

## Zippy assistant and knowledge

### Launcher and panel shell (`ZippyLauncher`, `ZippyContext`, `Layout`)
- [ ] ZIP-001 — A floating round Zippy button (lightning icon, tooltip "Ask Zippy (⌘J) · drag to move") appears on every app-shell page for every role. Clicking it opens the panel — components/zippy/ZippyLauncher.tsx:232; components/layout/Layout.tsx:116 — —
- [ ] ZIP-002 — Drag the launcher anywhere; a 6 px threshold tells a drag from a click. It stays where it's dropped, kept inside the screen edges and re-clamped when the window resizes — components/zippy/ZippyLauncher.tsx:159 — localStorage `zippy-launcher-xy` (removes legacy `zippy-launcher-pos` and `zippy-launcher-corner`)
- [ ] ZIP-003 — The launcher defaults to bottom-right. On phones and tablets (≤1080 px) that default corner is raised above the bottom nav; a launcher the rep has dragged is left where it is (mobile) — index.css:2517 — —
- [ ] ZIP-004 — ⌘J / Ctrl+J toggles the Zippy panel from anywhere in the app — components/zippy/ZippyLauncher.tsx:144 — —
- [ ] ZIP-005 — Esc closes Zippy. It doesn't when another modal or drawer is open with focus outside Zippy, or when Esc was already handled (e.g. cancelling a rename) — components/zippy/ZippyLauncher.tsx:149 — —
- [ ] ZIP-006 — The panel slides in from the right (max 520 px wide, full width on phones) over a blurred scrim. Clicking the scrim or Close (×) closes it — components/zippy/ZippyPanel.tsx:464, 473, 554 — —
- [ ] ZIP-007 — The mobile bottom nav hides while Zippy is open so it doesn't cover the composer (mobile) — components/layout/MobileNav.tsx:126 — —
- [ ] ZIP-008 — Zippy state is shared across the whole app shell: open or closed; the active conversation, kept across navigation but lost on reload; a pending prompt any page can hand over to be sent automatically — components/zippy/ZippyContext.tsx:25 — —

### Conversations and history (`ZippyPanel`)
- [ ] ZIP-009 — Opening the panel loads: the 30 most recent conversations (pinned first, archived excluded); personal and workspace index status; Gmail connection status; the account names the user can see — components/zippy/ZippyPanel.tsx:116 — zippyApi.listConversations (GET /api/v1/zippy/conversations?limit=30); knowledgeApi.status (GET /api/v1/knowledge/status?scope=user|admin); personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status); zippyApi.getCompanies (GET /api/v1/zippy/companies)
- [ ] ZIP-010 — "New chat" (+) starts a blank, unsaved thread. The server creates the conversation on the first send and titles it from the first line of the message (80 characters) — components/zippy/ZippyPanel.tsx:538, 380; app/services/zippy_agent.py:1025 — zippyApi.send (POST /api/v1/zippy/send)
- [ ] ZIP-011 — "Chat history" (clock icon) toggles a full-panel history view with a "Back to chat" button — components/zippy/ZippyPanel.tsx:544, 567, 573 — —
- [ ] ZIP-012 — Refresh the history list; the icon spins while it loads — components/zippy/ZippyPanel.tsx:590 — zippyApi.listConversations (GET /api/v1/zippy/conversations)
- [ ] ZIP-013 — Search conversations by title. The filter runs in the browser and jumps back to page 1 — components/zippy/ZippyPanel.tsx:613, 264 — —
- [ ] ZIP-014 — History is grouped Pinned / Today / Yesterday / Earlier this week / This month / Older. Each row shows: the title; "Completed in Ns · N messages", or "N messages"; a relative age (now / 5m / 3h / 2d / 1mo) — components/zippy/ZippyPanel.tsx:632, 932, 738, 753 — —
- [ ] ZIP-015 — Open a past conversation to load its full thread ("Loading conversation…") — components/zippy/ZippyPanel.tsx:721, 174 — zippyApi.getConversation (GET /api/v1/zippy/conversations/{id})
- [ ] ZIP-016 — Pin or unpin a conversation from the row's hover actions. The list re-sorts at once, before the server confirms, and shows a pin icon — components/zippy/ZippyPanel.tsx:760, 424 — zippyApi.update (PATCH /api/v1/zippy/conversations/{id} {is_pinned})
- [ ] ZIP-017 — Rename a conversation inline from its history row: Save/Cancel buttons, Enter saves, Esc cancels — components/zippy/ZippyPanel.tsx:768, 678 — zippyApi.update (PATCH /api/v1/zippy/conversations/{id} {title})
- [ ] ZIP-018 — Rename the open conversation by clicking its title in the panel header (Enter saves, Esc cancels) — components/zippy/ZippyPanel.tsx:505 — zippyApi.update (PATCH /api/v1/zippy/conversations/{id})
- [ ] ZIP-019 — History pages through 20 rows at a time, with Prev / Next and "Page X of Y" — components/zippy/ZippyPanel.tsx:788 — —
- [ ] ZIP-020 — History empty states: "No conversations yet. Click the + icon…" and "No sessions match your search." — components/zippy/ZippyPanel.tsx:625 — —

### Thread and sending (`ZippyPanel`)
- [ ] ZIP-021 — An empty thread shows a welcome screen with four starter cards: Pick a Drive folder, Last client call, Search files, ROI Analysis. Clicking a card sends its prompt straight away — components/zippy/ZippyPanel.tsx:234, 1012 — zippyApi.send (POST /api/v1/zippy/send)
- [ ] ZIP-022 — Send a message and get the whole reply in one response (no streaming): the user's bubble appears before the server answers; "Zippy is thinking…" shows while waiting; the thread scrolls down automatically — components/zippy/ZippyPanel.tsx:285, 845, 212 — zippyApi.send (POST /api/v1/zippy/send)
- [ ] ZIP-023 — Every send carries the browser's time zone, so "today" and "tomorrow" resolve in the user's own day — lib/api/integrations.ts:311, 330 — zippyApi.send {timezone}
- [ ] ZIP-024 — A reply only lands in the thread it was sent from: the user can switch chats, or send in another chat, while waiting; a second send in the same thread is blocked until the reply arrives; history refreshes after every reply — components/zippy/ZippyPanel.tsx:290, 315, 337 — zippyApi.send; zippyApi.listConversations
- [ ] ZIP-025 — Other pages can hand Zippy a pre-written prompt, which opens the panel and sends it automatically. "Create with Zippy" uses this — components/zippy/ZippyPanel.tsx:128 — zippyApi.send
- [ ] ZIP-026 — A red error banner above the composer shows the server's message when a send or load fails. When a rename or pin fails, the list is re-fetched — components/zippy/ZippyPanel.tsx:858, 413, 439 — —
- [ ] ZIP-027 — The footer shows "Grounded in N files · Last synced Xm ago" (personal plus workspace index). When nothing is indexed, it links to Settings instead — components/zippy/ZippyPanel.tsx:867 — knowledgeApi.status (GET /api/v1/knowledge/status)

### Composer (`ZippyComposer`)
- [ ] ZIP-028 — The message box grows with the text (about 80–220 px). Enter sends, Shift+Enter adds a line; Send is disabled when the box is empty or a reply is pending — components/zippy/ZippyComposer.tsx:91, 115, 393 — —
- [ ] ZIP-029 — Voice input: a large mic button starts and stops browser speech-to-text (en-US), typing a live transcript into the box. Browsers without support show a "use Chrome or Edge" alert — components/zippy/ZippyComposer.tsx:174, 288 — —
- [ ] ZIP-030 — Voice transcripts fix misheard company names by fuzzy-matching them (>70% similar) against the account names the user can see — components/zippy/ZippyComposer.tsx:19, 204 — zippyApi.getCompanies (GET /api/v1/zippy/companies)
- [ ] ZIP-031 — Attach one image with the paperclip, e.g. a LinkedIn profile screenshot (PNG, JPEG, GIF or WebP, up to 3.5 MB). A thumbnail and filename preview appear with a remove (×) button; invalid files show an inline error — components/zippy/ZippyComposer.tsx:372, 122, 241 — zippyApi.send {image_base64, image_media_type}
- [ ] ZIP-032 — Drag an image onto the composer to attach it; the border highlights while dragging — components/zippy/ZippyComposer.tsx:154 — —
- [ ] ZIP-033 — The image goes with that one message only and isn't saved with the conversation. With no text, the user bubble shows "(attached <filename>)" — components/zippy/ZippyPanel.tsx:303 — zippyApi.send

### Message rendering (`ZippyMessageBubble`)
- [ ] ZIP-034 — User messages are dark bubbles on the right; assistant messages sit on the left with the Zippy avatar. Each shows the local clock time — components/zippy/ZippyMessageBubble.tsx:146, 167, 607 — —
- [ ] ZIP-035 — Replies render simple markdown: paragraphs, bullet lists, headings, bold, italic, inline code, [label](url) links and bare URLs. Web links open in a new tab — components/zippy/ZippyMessageBubble.tsx:435, 484, 527 — —
- [ ] ZIP-036 — Unsafe link targets in model output (javascript:, data:) render as plain text, never as clickable links — components/zippy/ZippyMessageBubble.tsx:555 — —
- [ ] ZIP-037 — A generated document shows as a chip (filename, summary, "Open"). It opens the editable Google Drive copy if the upload worked, otherwise the stored download link — components/zippy/ZippyMessageBubble.tsx:180, 191 — GET /api/v1/zippy/documents/{token} (app/api/v1/endpoints/zippy.py:226)
- [ ] ZIP-038 — In old conversations, the JSON confirmation blocks the model used to type into replies (confirm_deal_update / confirm_task_create) are hidden from the text — components/zippy/ZippyMessageBubble.tsx:38 — —

### Confirm cards (Zippy's only write path)
- [ ] ZIP-039 — A deal-update proposal shows as an "Update <deal>" card. Each changed field (see ZIP-056) gets a row with the old value struck through and the new value beside it — components/zippy/ZippyMessageBubble.tsx:316, 331; app/services/zippy_actions.py:155 — —
- [ ] ZIP-040 — A task proposal shows as a "New task" card with Title, Linked to (record and type), Due (Today / Tomorrow / a date with time), Priority and Notes — components/zippy/ZippyMessageBubble.tsx:346 — —
- [ ] ZIP-041 — Confirm ("Confirm update" or "Create task", showing "Applying…") applies the change. A deal update follows the normal deal rules; a new task is assigned to whoever confirmed — components/zippy/ZippyMessageBubble.tsx:385; components/zippy/ZippyPanel.tsx:348 — zippyApi.confirmAction (POST /api/v1/zippy/messages/{messageId}/actions/{actionId}/confirm)
- [ ] ZIP-042 — Cancel dismisses the proposal: "Cancelled — nothing was changed." — components/zippy/ZippyMessageBubble.tsx:394; components/zippy/ZippyPanel.tsx:359 — zippyApi.cancelAction (POST /api/v1/zippy/messages/{messageId}/actions/{actionId}/cancel)
- [ ] ZIP-043 — The card keeps its server-side outcome after a reload: Applying; "✓ Deal updated" or "✓ Task created", with an "Open deal" link; Cancelled; "Not applied: <reason>". If a click fails, the error shows on the card and the thread reloads — components/zippy/ZippyMessageBubble.tsx:405; components/zippy/ZippyPanel.tsx:369 — zippyApi.getConversation (GET /api/v1/zippy/conversations/{id})
- [ ] ZIP-044 — The server enforces these rules when a card is proposed or confirmed: the deal must be visible to the confirming user and not deleted; the stage must be one of the workspace's stages; Closed Lost needs a close reason; value can't be negative; health can't be set; a confirm stuck in "applying" can be retried after 5 minutes — app/services/zippy_actions.py:136, 186, 59 — —

### What Zippy can do (backend tools, reached through chat)
- [ ] ZIP-045 — Answers are grounded in Drive knowledge. Every non-greeting message automatically pulls the top snippets from the personal and workspace folders, and a search_knowledge_base tool can search deeper — app/services/zippy_agent.py:1179; app/services/zippy_tools.py:41 — zippyApi.send (POST /api/v1/zippy/send)
- [ ] ZIP-046 — Zippy can search the rep's Gmail and read whole threads for context. Needs the personal Gmail connection — app/services/zippy_tools.py:418, 440 — zippyApi.send
- [ ] ZIP-047 — Generate a MOM (minutes of meeting) .docx by rewriting Beacon's Drive MOM template from a pasted transcript — app/services/zippy_tools.py:87 — zippyApi.send
- [ ] ZIP-048 — Draft an NDA .docx from the Drive NDA template for the chosen jurisdiction — app/services/zippy_tools.py:162 — zippyApi.send
- [ ] ZIP-049 — Generate a Business Proposal (lite or main variant) as an editable Google Doc from Gmail threads and transcripts. Asking for changes regenerates it with those changes — app/services/zippy_tools.py:251 — zippyApi.send
- [ ] ZIP-050 — Generate an ROI Analysis as a live, formula-driven Google Sheet from the ROI Excel template. Zippy first collects the survey answers (Q2–Q14) — app/services/zippy_tools.py:319 — zippyApi.send
- [ ] ZIP-051 — Generate a PoC Kickoff Google Doc from email threads — app/services/zippy_tools.py:460 — zippyApi.send
- [ ] ZIP-052 — Generate a PoC Demo deck as Google Slides. Slides 3–5 are rewritten for the client and the client name is swapped in — app/services/zippy_tools.py:504 — zippyApi.send
- [ ] ZIP-053 — Create a free-form Word document from markdown, e.g. one-pagers, briefs or follow-up emails as .docx — app/services/zippy_tools.py:644 — zippyApi.send
- [ ] ZIP-054 — Draft LinkedIn messages in three tones (Challenge-First, Consultative, Direct), from text or from a profile screenshot — app/services/zippy_tools.py:550 — zippyApi.send
- [ ] ZIP-055 — "Call <name> [at <company>]" looks up the prospect's phone number: with exactly one full-name match, the Aircall softphone dials automatically, but only from a live reply (never a reopened chat) and only if the softphone is on; otherwise Zippy lists the candidates — app/services/zippy_tools.py:666; components/zippy/ZippyPanel.tsx:330 — zippyApi.send, then window.__aircallDial
- [ ] ZIP-056 — Find a deal by name and propose changes through chat: next step and its due date, stage, close reason, value, estimated close date, description and tags. Changes are applied through the ZIP-039 card — app/services/zippy_tools.py:691, 710 — zippyApi.send
- [ ] ZIP-057 — Explain why a deal has its health score and what would improve it — app/services/zippy_tools.py:781 — zippyApi.send
- [ ] ZIP-058 — Find a deal, contact or company and propose a linked manual task (ZIP-040 card). If no priority is given, it is derived from the due date — app/services/zippy_tools.py:800, 823; app/services/zippy_actions.py:438 — zippyApi.send
- [ ] ZIP-059 — Document retention, all server-side: generated files go to the user's Drive when possible; otherwise they stay downloadable by token link for 30 days (configurable) and are purged nightly at 03:30 UTC; expired or missing links show a friendly "ask Zippy to regenerate" page; legacy `/zippy_outputs` links return 410 — app/services/zippy_docs/storage.py:82; app/celery_app.py:103; app/api/v1/endpoints/zippy.py:226; app/main.py:212 — GET /api/v1/zippy/documents/{token}
- [ ] ZIP-060 — The workspace system prompt (edited in Settings, SET-108 to SET-111) takes effect from the next user turn. An override that lacks the required tool sections is silently replaced by the built-in default (admin) — app/services/zippy_agent.py:995; pages/Settings.tsx:3340 — settingsApi.getZippySystemPrompt (GET /api/v1/settings/zippy-system-prompt); settingsApi.updateZippySystemPrompt (PATCH /api/v1/settings/zippy-system-prompt)

### "Create with Zippy" menu (`ZippyDocDropdown`)
- [ ] ZIP-061 — The "Create with Zippy ▾" button opens a menu of document types; clicking outside closes it — components/zippy/ZippyDocDropdown.tsx:70, 29 — —
- [ ] ZIP-062 — The deal drawer's menu offers Business Proposal, NDA (India jurisdiction), ROI Analysis, PoC Kickoff and PoC Demo PPT, then MOM after a divider. Each prompt is pre-filled with the company, stage, AE and deal value in its currency — components/deal/DealDetailDrawer.tsx:1500 — zippyApi.send
- [ ] ZIP-063 — The meeting detail page's menu offers MOM (company or meeting title, date, meeting type), PoC Kickoff and Business Proposal — pages/MeetingDetail.tsx:991 — zippyApi.send
- [ ] ZIP-064 — With no conversation open, picking an item opens Zippy and sends the prompt. With one open, a dialog asks "Where should Zippy create this?" with New conversation / Add to current; clicking outside dismisses it — components/zippy/ZippyDocDropdown.tsx:40, 126 — —

### Knowledge source (`KnowledgeSourcePanel`, shown in Settings)
- [ ] ZIP-065 — The "Knowledge Source" panel ("What Beacon & Zippy can read from your Drive") appears in Settings on both the Email Sync and Zippy tabs. Admins see different explanation text — pages/Settings.tsx:2111, 3235; components/zippy/KnowledgeSourcePanel.tsx:226 — —
- [ ] ZIP-066 — The panel needs the personal Gmail connection, because Drive access is granted in the same consent. Without it, a warning banner shows and the folder buttons are disabled — components/zippy/KnowledgeSourcePanel.tsx:261, 471 — —
- [ ] ZIP-067 — The workspace folder card ("Shared across every user") shows only to admins (admin) — components/zippy/KnowledgeSourcePanel.tsx:327 — —
- [ ] ZIP-068 — The personal folder card ("Only visible to you") shows to every user — components/zippy/KnowledgeSourcePanel.tsx:344 — —
- [ ] ZIP-069 — Each folder card shows the folder name (or "Not selected"), "Owned by <account>" and a short description — components/zippy/KnowledgeSourcePanel.tsx:452 — —
- [ ] ZIP-070 — "Choose folder" / "Change folder" opens the Drive folder picker (SHL-069), titled for that scope. Saving shows a success banner and a toast; setting the workspace folder is admin-only. Same actions as SET-027 and SET-028 (admin) — components/zippy/KnowledgeSourcePanel.tsx:468; pages/Settings.tsx:380, 391, 4053 — driveApi.selectFolder (POST /api/v1/drive/folder/select); driveApi.selectAdminFolder (POST /api/v1/drive/folder/select-admin)
- [ ] ZIP-071 — "Clear" removes the personal folder; the workspace folder has no Clear button. Same action as SET-029 — components/zippy/KnowledgeSourcePanel.tsx:480; pages/Settings.tsx:402 — driveApi.clearFolder (POST /api/v1/drive/folder/clear)
- [ ] ZIP-072 — The current personal and workspace folders load once Gmail is connected. Same as SET-026 — pages/Settings.tsx:355, 368 — driveApi.getCurrentFolder (GET /api/v1/drive/folder/current); driveApi.getAdminFolder (GET /api/v1/drive/folder/admin)
- [ ] ZIP-073 — Index stats per folder: Files, Chunks, Skipped (only when any), Failed (only when any, in red), and Last synced (relative, or "never") — components/zippy/KnowledgeSourcePanel.tsx:517 — knowledgeApi.status (GET /api/v1/knowledge/status?scope=user|admin)
- [ ] ZIP-074 — "Sync now" re-indexes only changed files in the background ("Syncing…" on the button). Syncing the workspace folder is admin-only (admin) — components/zippy/KnowledgeSourcePanel.tsx:546, 158 — knowledgeApi.reindex (POST /api/v1/knowledge/reindex?force=false); knowledgeApi.reindexAdmin (POST /api/v1/knowledge/reindex-admin?force=false)
- [ ] ZIP-075 — "Force rebuild" re-indexes every file and ignores the modified-time cache — components/zippy/KnowledgeSourcePanel.tsx:559 — knowledgeApi.reindex / knowledgeApi.reindexAdmin (?force=true)
- [ ] ZIP-076 — "Reset" deletes everything indexed for that scope, after a browser confirm. It's disabled when nothing is indexed; the workspace reset is admin-only (admin) — components/zippy/KnowledgeSourcePanel.tsx:567, 194 — knowledgeApi.reset (POST /api/v1/knowledge/reset); knowledgeApi.resetAdmin (POST /api/v1/knowledge/reset-admin)
- [ ] ZIP-077 — Background indexing progress: a notice reads "Indexing started — large folders take a few minutes." or "already running"; status is polled every 5 s, for up to about 60 min, until it finishes; a report then shows "indexed X / Y files · N chunks · N unchanged · N failed" — components/zippy/KnowledgeSourcePanel.tsx:138, 174, 129 — knowledgeApi.status (GET /api/v1/knowledge/status?scope=…)
- [ ] ZIP-078 — A sync starts automatically when a folder is picked or changed, or when Settings opens on a folder that has never been indexed. An already-indexed folder isn't re-scanned on every visit — components/zippy/KnowledgeSourcePanel.tsx:106; components/zippy/knowledgeAutoIndex.ts:12 — knowledgeApi.reindex / knowledgeApi.reindexAdmin
- [ ] ZIP-079 — "Show/Hide indexed files (N)" lists up to 50 files. Each links to Drive and shows its chunk count, "skipped: reason" in grey, or "error: …" in red — components/zippy/KnowledgeSourcePanel.tsx:580, 697 — —
- [ ] ZIP-080 — What the indexer reads: Google-native docs and supported files, plus audio and video, which it transcribes (up to 200 MB and 90 min). Unsupported or oversized files are skipped, not failed. Nothing re-indexes on a schedule — app/services/knowledge_indexer.py:220; app/config.py:339 — —

## Pipeline

### Page, data loading and live updates (`/pipeline`)
- [ ] PIP-001 — `/` redirects to `/pipeline`, so the deal board is the app's landing page. Desktop shows a left rail plus the board; screens ≤768 px get a separate mobile layout — App.tsx:129; pages/Pipeline.tsx:3091, 3451; hooks/useMobileLayout.ts:5 — —
- [ ] PIP-002 — The board loads every deal grouped by stage, plus the workspace's configured stages (label, colour, active/closed group). If the settings fail, it falls back to the 18 built-in stages — pages/Pipeline.tsx:1923, 121 — dealsApi.board (GET /api/v1/deals/board?pipeline_type=deal); settingsApi.getDealStages (GET /api/v1/settings/deal-stages)
- [ ] PIP-003 — Deals sitting in a stage that's no longer configured still show, as extra "ghost" columns labelled with the stage id, so nothing disappears. Only configured stages are offered to the deal drawer as move targets — pages/Pipeline.tsx:1884, 3612 — —
- [ ] PIP-004 — Every signed-in teammate sees the whole deal pipeline; the server no longer scopes deals by owner — app/services/permissions.py:94; app/api/v1/endpoints/deals.py:270 — dealsApi.board
- [ ] PIP-005 — Live board: any user's deal create, update, stage move or delete refreshes every open board through an authenticated SSE stream. Bursts coalesce into one refresh after 500 ms — pages/Pipeline.tsx:2054; hooks/useBoardStream.ts:116, 138 — GET /api/v1/deals/board/stream (SSE read through fetch)
- [ ] PIP-006 — Live-update recovery: reconnect with backoff, 3 s doubling to 60 s, for 6 tries; stop on 401/403; start again when the browser comes back online, the tab becomes visible, or another tab signs in; one catch-up refresh after each reconnect — hooks/useBoardStream.ts:146, 158, 191, 216, 245 — GET /api/v1/deals/board/stream
- [ ] PIP-007 — If the board never loaded, an error card says "The pipeline didn't load … Retry" instead of showing an empty $0 board. A later failed refresh keeps the last good board — pages/Pipeline.tsx:1257, 1945, 3374 — dealsApi.board
- [ ] PIP-008 — While loading: skeleton cards (3 per active stage, 1 per closed stage) and "—" placeholder summary tiles — pages/Pipeline.tsx:1176, 3426, 2376 — —
- [ ] PIP-009 — Board header: a "Deals Board" or "Deals Table" title; an "N visible" / "Loading..." / "Not loaded" pill; the hint "Drag to move stages · Click to open deal"; "Updating lane..." while a move is saving — pages/Pipeline.tsx:3363-3369 — —

### Desktop left rail: actions menu, view, funnel summary and export
- [ ] PIP-010 — "More actions" (⋯) menu: Import CRM (admin, or perm:crm_import); Open Prospecting, which goes to `/prospecting`; New Deal, which opens the create modal at the first active stage — pages/Pipeline.tsx:3111, 3133, 3155, 3165 — —
- [ ] PIP-011 — The "View" rail has one entry, "Deals — Sales pipeline". Clicking it also resets every filter — pages/Pipeline.tsx:3173 — —
- [ ] PIP-012 — Funnel summary tiles (Active, Inactive, ToFU, MoFU, BoFU, Total) count the currently filtered deals, using the workspace's stage-to-bucket mapping — pages/Pipeline.tsx:2296, 3191 — settingsApi.getPipelineSummarySettings (GET /api/v1/settings/pipeline-summary)
- [ ] PIP-013 — A weighted pipeline line (e.g. "wtd $410k") sits under the Active/ToFU/MoFU/BoFU tiles. It is value × the workspace stage probability, summed per currency, with full amounts in a tooltip. It is hidden if probabilities fail to load — pages/Pipeline.tsx:2313, 2368, 2072 — performanceApi.getSettings (GET /api/v1/performance/settings)
- [ ] PIP-014 — The gear opens "Deal summary settings": tick which stages count as Active, Inactive, ToFU, MoFU and BoFU; choose which summary tiles the team sees; Reset defaults, then Save settings (admin) — pages/Pipeline.tsx:3188, 538, 597, 622, 2997 — settingsApi.updatePipelineSummarySettings (PATCH /api/v1/settings/pipeline-summary)
- [ ] PIP-015 — "Export visible list" downloads a CSV of every visible (filtered) deal across stages (pipeline-deals-visible-<date>.csv). It is disabled while loading or when the list is empty — pages/Pipeline.tsx:3216, 2516 — — (client-side CSV)
- [ ] PIP-016 — Deal CSV columns: Deal Name, Company, Stage, Value, Currency, Owner, Geography; Health, Health Score, Priority, Commit, Close Date, Days In Stage; Last Activity, Contacts, Tags, Next Step, Source; Marketing Lead, Marketing Source, Deal ID, Company ID — pages/Pipeline.tsx:2459 — —

### Filters and search (desktop rail)
- [ ] PIP-017 — The search box filters deals by deal or company name. On the prospect board it matches name, email, title and company — pages/Pipeline.tsx:3227, 2116 — —
- [ ] PIP-018 — "Mine" one-click toggle shows only deals assigned to me, labelled "Mine ✓" while on — pages/Pipeline.tsx:3233-3253 — URL ?assignee=
- [ ] PIP-019 — Stage multi-select hides the unselected columns; kept in the URL — pages/Pipeline.tsx:3258, 2602 — URL ?stage= (repeatable)
- [ ] PIP-020 — Assignee multi-select (every user plus "Unassigned"); kept in the URL — pages/Pipeline.tsx:3259, 2635 — URL ?assignee=; getCachedUsers (GET /api/v1/auth/users/all)
- [ ] PIP-021 — Geography filter: India, America, Rest of the World, Unassigned. Free-text geography values (US, NA, LATAM, APAC, ANZ …) are mapped onto these three — pages/Pipeline.tsx:3260, 487 — —
- [ ] PIP-022 — Tags filter; the options are the tags present on deals — pages/Pipeline.tsx:3261 — —
- [ ] PIP-023 — Source filter: the standard sources plus any other source value found on deals — pages/Pipeline.tsx:3262, 2434 — —
- [ ] PIP-024 — Marketing-lead filter: all marketing leads; one channel: Google, Meta, Reddit, ChatGPT, Twitter, Bing, Quora, G2 or LinkedIn Ads, Other, or Events; not a marketing lead. Leaving Events clears the event filter — pages/Pipeline.tsx:3263, 2435 — —
- [ ] PIP-025 — The event filter appears only when Events or "All marketing leads" is chosen. Its options are the shared event list plus events already on deals; matching ignores case — pages/Pipeline.tsx:3264, 2440 — eventOptionsApi.list (GET /api/v1/events/options)
- [ ] PIP-026 — Priority filter (P0, P1, P2) — pages/Pipeline.tsx:3265 — —
- [ ] PIP-027 — Health filter (Green, Yellow, Red) — pages/Pipeline.tsx:3266 — —
- [ ] PIP-028 — Close Date filter: overdue, this week, next 30 days, no close date. Closed stages are excluded, and it compares on close_date_est — pages/Pipeline.tsx:3267, 2167 — —
- [ ] PIP-029 — Next Step filter: has a next step / no next step — pages/Pipeline.tsx:3268 — —
- [ ] PIP-030 — Activity filter: no activity for 7+, 14+ or 30+ days, or none captured. It uses last activity or the engagement timestamps — pages/Pipeline.tsx:3269, 2189 — —
- [ ] PIP-031 — Contacts filter: has contacts / no contacts linked — pages/Pipeline.tsx:3270 — —
- [ ] PIP-032 — "AE Triage — Needs attention" checkbox shows open deals with no next step, an overdue next step, no linked contact, or no touch for 14+ days. Kept in the URL — pages/Pipeline.tsx:3273, 2212, 2625 — URL ?needs_attention=1
- [ ] PIP-033 — "Deal Aging — Stalled only" shows deals past the workspace's per-stage business-day threshold, using the server's is_stalled flag (the same rule the scorecard uses). Kept in the URL — pages/Pipeline.tsx:3287, 2612 — URL ?stalled=1
- [ ] PIP-034 — "Close Date Hygiene" checkboxes: "Overdue close dates only" and "Missing close date only". They cover open deals only and compare by local calendar date; kept in the URL — pages/Pipeline.tsx:3301, 2645, 2655 — URL ?overdue=1, ?missing_close_date=1
- [ ] PIP-035 — A "Close month: YYYY-MM" chip with a Clear button. Only a deep link sets it — pages/Pipeline.tsx:3320, 2183 — URL ?close_month=
- [ ] PIP-036 — "Commit to Deal — Committed only" filter (commit_to_deal) — pages/Pipeline.tsx:3343 — —
- [ ] PIP-037 — A "Reset" link clears every filter and the filter params in the URL. It shows only while a filter is active — pages/Pipeline.tsx:3223, 2568 — —
- [ ] PIP-038 — Filter dropdowns: search inside the options; an "All …" option and a Clear link; a count badge when more than one value is selected; Esc or an outside click closes them — components/filters/MultiSelectFilter.tsx:6, 48, 127 — —
- [ ] PIP-039 — Deep links: `/pipeline` with `?stage`, `?assignee`, `?stalled`, `?overdue`, `?missing_close_date`, `?needs_attention` or `?close_month` opens with those filters applied — pages/Pipeline.tsx:2078 — URL params
- [ ] PIP-040 — The same filters drive the board columns, column totals, table, summary tiles, weighted values and every CSV export — pages/Pipeline.tsx:2108, 2296, 2516 — —

### Board columns and deal cards
- [ ] PIP-041 — A kanban column per stage: stage colour dot, label and count badge; closed-group columns greyed out; a divider between the active and closed groups — pages/Pipeline.tsx:1271, 1291, 3422 — —
- [ ] PIP-042 — A column's "+" opens New Deal with that column's stage preselected — pages/Pipeline.tsx:1306, 3423 — —
- [ ] PIP-043 — A column's download icon exports that stage's visible deals to CSV (pipeline-deals-<stage>-<date>.csv). It is disabled when the column is empty — pages/Pipeline.tsx:1301, 2516 — —
- [ ] PIP-044 — The column "Total" is summed per currency and never converted, e.g. "$1.2M + ₹40k + N more". The tooltip lists full amounts with deal counts; the total is green when positive — pages/Pipeline.tsx:1309; pages/pipeline/currencyTotals.ts:20, 55 — —
- [ ] PIP-045 — Columns show 12 cards per page, with Previous/Next and "1–12 of N". Paging resets when any filter changes — components/PagedCards.tsx:4; pages/Pipeline.tsx:3429 — —
- [ ] PIP-046 — A deal card shows: name and company; value in the deal's own currency; the next step, with the date it was last updated; up to 2 tags; the owner's initials avatar (name on hover); a P0/P1/P2 priority chip (red/orange/green) — pages/Pipeline.tsx:1082, 1134, 1144, 1150, 1162 — —
- [ ] PIP-047 — The close-date badge shows only from Qualified Lead onward (and on Closed Won/Lost and Churned), and turns red once the date has passed. It uses Close Date, never the meeting date — pages/Pipeline.tsx:63, 1094, 1118 — —
- [ ] PIP-048 — A days-in-stage chip (e.g. "12d"). It turns amber when the deal is stalled; the tooltip gives the stall threshold in business days — pages/Pipeline.tsx:1152 — —
- [ ] PIP-049 — "Rep" and "CL" (client) engagement chips: Active (≤3 days), Watch (4–7), Stale (>7) or No signal. The hover popover shows what happened, its source, a legend and the last-touch time — pages/Pipeline.tsx:282, 348, 1140 — —
- [ ] PIP-050 — Clicking a card opens the deal drawer (DEA-003) and writes `?deal=<id>` to the URL; closing the drawer removes it — pages/Pipeline.tsx:3429, 2697, 3617 — URL ?deal=
- [ ] PIP-051 — `/pipeline?deal=<id>` opens that deal's drawer even when it isn't on the board; an invalid id is dropped from the URL. Notifications, global search, company detail, meeting detail, sales analytics and the `/deals/:id` redirect all link this way — pages/Pipeline.tsx:2735 — dealsApi.get (GET /api/v1/deals/{id})
- [ ] PIP-052 — Saves and deletes made in the drawer update the board in place: the card moves to its new column or disappears — pages/Pipeline.tsx:2665, 2678 — —
- [ ] PIP-053 — Empty columns show "No deals" (or "No prospects") — pages/Pipeline.tsx:3437 — —

### Drag-and-drop stage moves and stage gates
- [ ] PIP-054 — Drag a deal card by its grip handle onto another column to change its stage. Target columns highlight while dragging; dropping on the same column does nothing — pages/Pipeline.tsx:1099, 1318, 2775 — —
- [ ] PIP-055 — A "Move this deal?" confirmation names the deal and its from/to stages. Confirm with "Yes, move it"; Cancel or Esc aborts, except while saving — pages/Pipeline.tsx:3619, 3630, 3815 — dealsApi.moveStage (PATCH /api/v1/deals/{id}/stage)
- [ ] PIP-056 — Moving to Closed Lost requires a close reason; Confirm stays disabled until one is picked. Closed Won asks for one optionally. Both take an optional detail note ("Powers the win/loss rollup") — pages/Pipeline.tsx:3637, 2826 — dealsApi.moveStage
- [ ] PIP-057 — Close reasons, mirroring the backend list: Budget, Timing, Built in-house, Lost to competitor, No response, Not a fit, Pricing, Champion left, POC unsuccessful, Terms not agreed, Other — lib/closeReasons.ts:7, 25 — —
- [ ] PIP-058 — MEDDPICC stage gate. Moving into these stages shows the listed fields with guidance text: Qualified Lead: Pain and Competition; POC Agreed: Metrics and Champion; POC WIP: Economic Buyer and Decision Criteria; POC Done: Decision Process; Commercial Negotiation: Paper Process — pages/Pipeline.tsx:84, 3662 — —
- [ ] PIP-059 — Each gate field has a level picker (Not Started / Identified / Validated / Confirmed, default Identified). The fields are optional. Filled ones save their notes and can only raise the deal's MEDDPICC level, never lower it — pages/Pipeline.tsx:3680, 3704, 2859 — dealsApi.get (GET /api/v1/deals/{id}); dealsApi.update (PUT /api/v1/deals/{id})
- [ ] PIP-060 — Moving into Qualified Lead requires at least one Use Case, prefilled from the deal's current use cases. The options: Implementation Automation, Support and Hypercare Automation, Workflow Automation, Product Agent Studio, Cross System Orchestration, Presales — pages/Pipeline.tsx:50, 2785, 3706, 3751 — dealsApi.update
- [ ] PIP-061 — Chosen use cases are merged with any that another user added while the modal was open. They are also added to the deal's account, never removed from it — pages/pipeline/stageGate.ts:9; pages/Pipeline.tsx:2805 — companiesApi.get (GET /api/v1/companies/{id}); companiesApi.patch (PATCH /api/v1/companies/{id})
- [ ] PIP-062 — The move saves first, then the notes and use cases: if the notes then fail, a "Moved without notes" warning tells the rep to add them from the deal; a rejected move shows a "Move failed" toast and reloads the board — pages/Pipeline.tsx:2842, 2886, 2900 — dealsApi.moveStage
- [ ] PIP-063 — What the server does on every move: writes a stage-history row, an activity and a milestone; stores the close reason on the deal; backfills the meeting-booked call; sends the stage-change alert email; broadcasts a live update to other boards — app/api/v1/endpoints/deals.py:1158, 258 — dealsApi.moveStage

### Table view
- [ ] PIP-064 — Board/Table toggle (deal tab only). The choice is kept in the URL; Board is the default and removes the param — components/ViewModeToggle.tsx:5; lib/viewMode.ts:14; pages/Pipeline.tsx:3367, 2396 — URL ?view=table
- [ ] PIP-065 — Table view: columns: select, Deal (with priority), Account, Stage, Value in the deal's currency, Owner, Health (with score), Close date (Qualified Lead onward), Next step, Last activity; clicking a row opens the drawer; no sorting; empty state "No deals match the current filters." — pages/pipeline/PipelineTableView.tsx:21, 41, 69; pages/Pipeline.tsx:3377 — —

### Bulk actions (deal tab, desktop board and table)
- [ ] PIP-066 — Select deals with the checkboxes on cards or table rows. A floating bar shows "N selected"; switching tabs clears the selection — pages/Pipeline.tsx:1108, 2529, 2565, 3521; pages/pipeline/PipelineTableView.tsx:49 — —
- [ ] PIP-067 — Bulk "Move to stage…" moves the selection to any stage. Unlike a drag, it shows no MEDDPICC or Use Case gate — pages/Pipeline.tsx:3525, 2537 — dealsApi.bulkUpdate (POST /api/v1/deals/bulk-update)
- [ ] PIP-068 — Bulk close to Closed Won or Lost opens "Close N deals?": one reason (required for Lost) and a detail note, applied to every selected deal — pages/Pipeline.tsx:3543, 3552, 3560 — dealsApi.bulkUpdate
- [ ] PIP-069 — Bulk "Reassign to…" a user, or to Unassigned — pages/Pipeline.tsx:3529 — dealsApi.bulkUpdate
- [ ] PIP-070 — Bulk "Add tag…": type the tag, then press Enter or the Add tag button — pages/Pipeline.tsx:3534 — dealsApi.bulkUpdate
- [ ] PIP-071 — The bulk bar also has: Export, which downloads the selected deals as CSV (pipeline-deals-selected-<date>.csv); Clear; a "Working…" indicator. A failure shows a toast and keeps the selection — pages/Pipeline.tsx:3536, 3537, 2555, 2549 — dealsApi.bulkUpdate
- [ ] PIP-072 — Server rules for bulk updates: at most 200 deals per call; deals the user can't see are skipped; every stage transition is validated first, and the update is all-or-nothing; one alert email lists every deal moved — app/api/v1/endpoints/deals.py:620 — POST /api/v1/deals/bulk-update

### Create deal ("New Deal" modal)
- [ ] PIP-073 — Opened from: the ⋯ New Deal item; a column's "+"; the global quick-create link `/pipeline?new=deal` (the param is removed once opened); the Prospecting page, which reuses the same modal — pages/Pipeline.tsx:631, 1899, 3611; pages/Contacts.tsx:4881 — URL ?new=deal
- [ ] PIP-074 — Fields (* = required): deal name*, company* (search picker, PIP-099), stage, priority (none or P0–P2); assigned AE* and assigned SDR* (any user), geography; meeting booked with* (Director … Head/Chief), meeting booked from* (Call/LinkedIn/Email); value, meeting booked date*; tags (comma-separated), deal source* (Inbound/Outbound/Referral/Partner/Event) — pages/Pipeline.tsx:759, 779, 788, 800, 808, 814, 822, 837, 842, 846, 855, 858 — dealsApi.create (POST /api/v1/deals/)
- [ ] PIP-075 — A "Marketing lead" checkbox adds a required marketing source (11 channels). Events then requires picking an event, with an "Edit event list" link; Other requires a free-text description — pages/Pipeline.tsx:893, 907, 922, 928, 932 — —
- [ ] PIP-076 — Missing required fields are highlighted and listed in "Complete required fields: …". The meeting-with, meeting-from and meeting-date fields become optional when the chosen stage's label contains "Marketing Lead" (MQL) — pages/Pipeline.tsx:651, 652, 681 — —
- [ ] PIP-077 — Duplicate guard: a live deal with the same name on the same account shows a warning with its stage and created date. The rep picks "Open existing deal" or "Create anyway" — pages/Pipeline.tsx:711, 941-956 — dealsApi.create (confirm_duplicate)
- [ ] PIP-078 — New deals are always created in USD; there is no currency picker here. The deal appears in its stage column straight away — pages/Pipeline.tsx:641, 2708 — dealsApi.create
- [ ] PIP-079 — The marketing source is stored as "<channel>", "events:<event name>" or "other:<text>". Filters, CSV export and the drawer all read this format — lib/dealSources.ts:44, 56 — —

### ClickUp CRM import
- [ ] PIP-080 — The "Import from CRM" modal explains the ClickUp Sales CRM sync. Items are matched by ClickUp task id and existing deals are overwritten with ClickUp values. New items become deals, with companies matched or created; nothing in Beacon is deleted (admin, or perm:crm_import for AE/SDR/marketing; the server enforces crm_import) — pages/Pipeline.tsx:971, 1017, 2384 — crmImportsApi.importClickUpSalesCrm (POST /api/v1/crm-imports/clickup-sales-crm)
- [ ] PIP-081 — The import runs as a background job: the UI polls every 5 s and shows "Import running for Ns"; the modal can't be closed while it runs; when done it reports deals seen/created/updated, subtasks, companies created/reused, activities, tasks and unmatched assignees, and refreshes the board — pages/Pipeline.tsx:3013, 995, 1026, 1062 — crmImportsApi.getImportStatus (GET /api/v1/crm-imports/status/{task_id})

### Prospect board (reachable only from the mobile Deals/Prospects toggle)
- [ ] PIP-082 — A "Prospects" toggle loads, on first open only, every prospect the user may see (slim cards, server cap 8,000), the prospect lane labels and the company list (mobile) — pages/Pipeline.tsx:3460, 1964, 2028 — contactsApi.board (GET /api/v1/contacts/board?prospect_only=true); settingsApi.getProspectStages (GET /api/v1/settings/prospect-stages); companiesApi.listAll (GET /api/v1/companies/)
- [ ] PIP-083 — Lanes: Outreach, In Progress, Meeting Booked, Negative Response, No Response, Not a Fit. Each prospect's lane is worked out from keywords in its outreach-lane, sequence, Instantly and tracking statuses — pages/Pipeline.tsx:142, 501 — —
- [ ] PIP-084 — When the server cuts the board short, a banner reads "Showing X of Y prospects. Filter by owner or stage to narrow the board." — pages/Pipeline.tsx:3403 — —
- [ ] PIP-085 — The prospect drawer (full record loaded in the background) shows: name, title, company, lane chip, tracking label and score; a "Ready to convert to deal" chip; summary tiles: Status, Positive signals, Last signal; contact info, Added date and "Uploaded by" — pages/Pipeline.tsx:1325, 1421-1443, 1588, 1807 — contactsApi.get (GET /api/v1/contacts/{id})
- [ ] PIP-086 — "Edit prospect" inline: first and last name, job title, company, email, phone, LinkedIn. "+ Add" next to a missing email, phone or LinkedIn opens the editor; Save is enabled only after a change — pages/Pipeline.tsx:1413, 1373, 1530, 1558 — contactsApi.update (PUT /api/v1/contacts/{id})
- [ ] PIP-087 — Quick actions in the prospect drawer: Send (mailto), Call (dials through the Aircall softphone when it's on, CAL-006) and a LinkedIn Profile link — pages/Pipeline.tsx:1553, 1567, 1579 — — (window.__aircallDial)
- [ ] PIP-088 — "Prospect Activity" feed: source badges (Instantly, Aircall, Beacon); a "Client response" highlight; call outcome, email subject, and the AI summary or the content — pages/Pipeline.tsx:1602, 1612, 2093 — activitiesApi.list (GET /api/v1/activities/?contact_id={id})
- [ ] PIP-089 — "Convert to Deal" is available only in Meeting Booked and only with a linked company. It: creates a "<Company> - <Prospect>" deal in Demo Done, with the prospect's AE, the company's geography, the tag converted_from_prospect and a preset next step; links the prospect as Champion; opens the new deal — pages/Pipeline.tsx:1424, 2943 — dealsApi.create (POST /api/v1/deals/); dealsApi.addContact (POST /api/v1/deals/{id}/contacts)
- [ ] PIP-090 — Convert rollback: if linking the prospect fails, the half-made deal is deleted. If the delete is refused, the deal opens with a "Prospect not linked" warning — pages/Pipeline.tsx:2966-2988 — dealsApi.delete (DELETE /api/v1/deals/{id})

### Mobile layout
- [ ] PIP-091 — Sticky mobile header: "Pipeline" or "Prospects" title, "N deals · M active", and a Deals/Prospects toggle (mobile) — pages/Pipeline.tsx:3452-3460 — —
- [ ] PIP-092 — Stage chips that scroll sideways ("All (N)", then each stage with its count) filter the list (mobile) — pages/Pipeline.tsx:3463 — —
- [ ] PIP-093 — The deal list is grouped by stage, 12 per page, with name, company, value and priority chip. Tapping a deal opens the drawer full screen (mobile) — pages/Pipeline.tsx:3473, 3480 — URL ?deal=
- [ ] PIP-094 — The prospect list is grouped by lane, 12 per page, each with a lane chip. Tapping a prospect opens its drawer full screen (mobile) — pages/Pipeline.tsx:3497, 3504 — contactsApi.get
- [ ] PIP-095 — Deal and prospect drawers take the whole screen on phones; tall modals are capped at screen height and scroll (mobile) — index.css:2577, 2588 — —

### Shared pickers, lists and formatting used by the pipeline
- [ ] PIP-096 — "Edit event list" modal, open to any role: rename, remove or add events (Enter adds); Save rejects an empty list and case-insensitive duplicates; a rename also renames the event on deals, marketing accounts and prospects, and the toast gives the count; a removed event only leaves the dropdowns — components/EventListEditor.tsx:13, 27, 116 — eventOptionsApi.save (PUT /api/v1/events/options)
- [ ] PIP-097 — One shared event list feeds every event dropdown, and all of them update together after a save. A built-in list is the fallback when the server can't be reached — lib/useEventOptions.ts:17, 32; lib/dealSources.ts:18 — eventOptionsApi.list (GET /api/v1/events/options)
- [ ] PIP-098 — Event dropdown with a pencil button. A saved value that's no longer in the list stays selectable. The marketing-channel pickers use it — components/EventListEditor.tsx:139 — —
- [ ] PIP-099 — Company picker: typing 2+ characters searches CRM and Account Sourcing companies (250 ms debounce, 50 results); an optional "No company" entry; the selected company's name is fetched if it isn't in the list; empty and searching states — components/SearchableCompanySelect.tsx:18, 40, 75, 231, 254 — companiesApi.search (GET /api/v1/companies/?q=); accountSourcingApi.listCompaniesPaginated (GET /api/v1/account-sourcing/companies?q=); companiesApi.get (GET /api/v1/companies/{id})
- [ ] PIP-100 — Stage ids show as their configured labels across the app (timeline, analytics, search, meetings), cached for 5 minutes, with a readable fallback — lib/stageLabels.ts:11, 36, 42, 50 — settingsApi.getDealStages (GET /api/v1/settings/deal-stages)
- [ ] PIP-101 — Currency handling: 20 supported currencies, 6 marked "popular" in pickers; amounts formatted in whole units; an unknown code is shown as a prefix; "—" when there's no value — lib/currencies.ts:15, 54 — —

## Deals

### Deal route and entry points (`pages/DealDetail.tsx`)
- [ ] DEA-001 — `/deals/:id` redirects to `/pipeline?deal={id}`, which opens that deal's drawer. Without an id it goes to `/pipeline` — pages/DealDetail.tsx:6-10 — —
- [ ] DEA-002 — The deep link `/pipeline?deal={id}` (handled by Pipeline, PIP-051) opens the drawer and switches to the Deals tab. It fetches the deal if it isn't on the board, drops an invalid id, and closing clears the param. Notifications, deal reminders, Zippy actions, analytics drilldowns and the meeting and company pages all use it — pages/Pipeline.tsx:2736, 2697 — dealsApi.get (GET /api/v1/deals/{id})

### Deal drawer: shell and header (`components/deal/DealDetailDrawer.tsx`)
- [ ] DEA-003 — Clicking a deal card or row opens the deal in a right-side drawer over the board. A backdrop click, X or Escape closes it; focus is trapped inside and returns to the opener on close — components/deal/DealDetailDrawer.tsx:621, 1327-1362; pages/Pipeline.tsx:3617 — —
- [ ] DEA-004 — On phones (≤768 px) the drawer takes the whole screen, its tab bar scrolls sideways, and the bottom nav hides while it is open (mobile) — index.css:2588, 2495; components/deal/DealDetailDrawer.tsx:1541 — —
- [ ] DEA-005 — Closing is blocked while a call is recording or uploading. A toast says "Stop the recording…" and the X button's tooltip changes — components/deal/DealDetailDrawer.tsx:610-619, 1426 — —
- [ ] DEA-006 — Click the deal name to rename it inline. Enter or blur saves; an empty or unchanged name is ignored — components/deal/DealDetailDrawer.tsx:1372-1398, 1024 — dealsApi.patch (PATCH /api/v1/deals/{id})
- [ ] DEA-007 — An "Open" button next to the title goes to the linked account page `/account-sourcing/{companyId}` — components/deal/DealDetailDrawer.tsx:1400-1423 — —
- [ ] DEA-008 — Provenance chips under the title: Source (friendly labels such as ClickUp migration or Gmail sync), Added date, Updated date — components/deal/DealDetailDrawer.tsx:1431; components/ProvenanceBar.tsx:53-125 — —
- [ ] DEA-009 — The stage badge dropdown moves the deal to any stage configured in Settings. Activities and the stage journey refresh after the move; a failure toasts "Move failed" — components/deal/DealDetailDrawer.tsx:1440-1480, 977-996 — dealsApi.moveStage (PATCH /api/v1/deals/{id}/stage)
- [ ] DEA-010 — Moving to Closed Won or Closed Lost opens a "Close · {stage}" prompt with 11 reasons and an optional detail note. The reason is required for Lost (Confirm stays disabled) and optional for Won; it feeds the win/loss rollup — components/deal/DealDetailDrawer.tsx:1282-1325, 998-1022; lib/closeReasons.ts:7 — dealsApi.moveStage (PATCH /api/v1/deals/{id}/stage with reason and reason_detail)
- [ ] DEA-011 — Rep and Client engagement cards show the last seller and buyer touch (email, call, meeting, transcript or note). Each is rated Active (≤3 days), Watch (≤7 days) or Stale, with a relative time; hovering shows "Based on", the source, "What happened" and the last touch — components/deal/DealDetailDrawer.tsx:193-329, 1482-1485 — —
- [ ] DEA-012 — "Create with Zippy" menu: Business Proposal, NDA (India jurisdiction), ROI Analysis, PoC Kickoff, PoC Demo PPT, MOM. Each hands Zippy a prompt prefilled with account, stage, AE and value (ZIP-062) — components/deal/DealDetailDrawer.tsx:1498-1535 — zippyApi.send (POST /api/v1/zippy/send)
- [ ] DEA-013 — Tabs: Overview, MEDDPICC (with score), Activity (with count), Timeline, Emails (with count), Tasks, Documents (with count). Opening a different deal resets to Overview — components/deal/DealDetailDrawer.tsx:1539-1576, 862-871 — —

### Overview: at-a-glance strip
- [ ] DEA-014 — The strip shows the amount in the deal's currency, the date of meeting, the stage age in days, and the health colour. The stage-age tooltip gives the stall threshold in business days and says when the deal is stalled — components/deal/DealDetailDrawer.tsx:338-430 — —
- [ ] DEA-015 — Edit the date of meeting in place: ✓ saves, ✗ clears, Enter saves, Escape cancels. Overdue dates show in red — components/deal/DealDetailDrawer.tsx:363-419 — dealsApi.patch (close_date_est)
- [ ] DEA-016 — The next step shows its text with a Due/Overdue chip. "✓ Done" clears the next step and its due date. When it's empty, an "Add a next step…" input saves on Enter or blur — components/deal/DealDetailDrawer.tsx:357-362, 431-461 — dealsApi.patch (next_step, next_step_due_at)
- [ ] DEA-017 — Reminder notice: "Beacon will remind {owner} on {due}" when the deal has an owner, otherwise "Assign an owner to get a reminder" (backend deal reminders) — components/deal/DealDetailDrawer.tsx:462-472 — —
- [ ] DEA-018 — Qualification criteria (rich text, SHL-065) appears once the deal is at or past Demo Done, or when it already has text. It carries a "Required after demo" badge and saves on blur — components/deal/DealDetailDrawer.tsx:474-502, 1128-1133 — dealsApi.patch (qualification_reason)

### Overview: Log a call (`components/deal/DealCallLogger.tsx`)
- [ ] DEA-019 — A collapsible "Log a call" card on Overview with a Start button. It can't collapse while recording and shows "Saved" after logging — components/deal/DealCallLogger.tsx:193-229; components/deal/DealDetailDrawer.tsx:1598-1609 — —
- [ ] DEA-020 — Optionally pick who you called from the deal's linked contacts (the first is preselected). Locked while recording — components/deal/DealCallLogger.tsx:100-103, 235-255 — —
- [ ] DEA-021 — An in-browser call recorder attached to the deal or contact: a one-time consent notice; Record, a live timer and a level meter; pause/resume and "Stop & save"; a silence prompt to discard or keep going. The recorder component belongs to the prospects area — components/deal/DealCallLogger.tsx:260-268; pages/contacts/CallRecordingPanel.tsx:211-290, 658-830 — callRecordingsApi.upload (POST /api/v1/calls/recordings/, multipart with consent timestamp)
- [ ] DEA-022 — After upload, the recording is polled every 3 s while Whisper transcribes and Claude classifies. The AI disposition (with % confidence) and summary prefill the form — pages/contacts/CallRecordingPanel.tsx:458-470; components/deal/DealCallLogger.tsx:114-117 — callRecordingsApi.get (GET /api/v1/calls/recordings/{id})
- [ ] DEA-023 — Edit the transcript to fix Whisper mistakes, retry transcription, or "Record again" — pages/contacts/CallRecordingPanel.tsx:494, 516, 870-960 — callRecordingsApi.retry (POST /api/v1/calls/recordings/{id}/retry); callRecordingsApi.patch (PATCH /api/v1/calls/recordings/{id})
- [ ] DEA-024 — Earlier recordings for this deal (the last 10): time, status, AI disposition, an expandable transcript, and delete — pages/contacts/CallRecordingPanel.tsx:181-187, 560-640 — callRecordingsApi.listForDeal (GET /api/v1/calls/recordings/?deal_id={id}&limit=10); callRecordingsApi.delete (DELETE /api/v1/calls/recordings/{id})
- [ ] DEA-025 — The disposition select (shared call outcomes) sets the suggested call status and pre-fills a suggested next step if none has been typed — components/deal/DealCallLogger.tsx:24-36, 105-112, 270-284 — —
- [ ] DEA-026 — Notes, Next step and a follow-up date-time (local time) on the call form — components/deal/DealCallLogger.tsx:286-322 — —
- [ ] DEA-027 — Save call: finishes and uploads any recording still running; logs a call activity with disposition, status, follow-up and recording id; updates the deal's next step and due date; refetches the deal — components/deal/DealCallLogger.tsx:119-180, 324-338 — activitiesApi.create (POST /api/v1/activities/); dealsApi.patch; dealsApi.get

### Overview: Deal Details form
- [ ] DEA-028 — Company: a searchable account combobox (server search, 40 results), "None" to unlink, and an Open link. It warns when no account is linked. Changing it re-links that account's contacts on the server — components/deal/DealDetailDrawer.tsx:1616-1707, 879-919 — accountSourcingApi.listCompaniesPaginated (GET /api/v1/account-sourcing/companies?q=); dealsApi.patch (company_id)
- [ ] DEA-029 — Assigned AE select (all users, or Unassigned) — components/deal/DealDetailDrawer.tsx:1710-1719 — dealsApi.patch (assigned_to_id)
- [ ] DEA-030 — Assigned SDR select (all users), shown at every stage — components/deal/DealDetailDrawer.tsx:1722-1731 — dealsApi.patch (sdr_id)
- [ ] DEA-031 — Amount: a decimal input showing the currency symbol. It saves on blur only when changed; clearing it saves an empty value — components/deal/DealDetailDrawer.tsx:1736-1760 — dealsApi.patch (value)
- [ ] DEA-032 — Currency select: 6 popular currencies (USD, INR, EUR, GBP, SGD, AUD), then 14 others. It saves immediately and re-formats the amount — components/deal/DealDetailDrawer.tsx:1761-1774, 654-662; lib/currencies.ts:15-37 — dealsApi.patch (currency_code)
- [ ] DEA-033 — Date of Meeting (close_date_est) saves on blur or Enter and drives analytics. The server logs a close-date change, or "demo rescheduled" on demo-scheduled deals — components/deal/DealDetailDrawer.tsx:1782-1805 — dealsApi.patch (close_date_est)
- [ ] DEA-034 — Health select: Green, Yellow, Red — components/deal/DealDetailDrawer.tsx:1808-1818 — dealsApi.patch (health)
- [ ] DEA-035 — Geography select: India, America, Rest of the World — components/deal/DealDetailDrawer.tsx:1821-1832 — dealsApi.patch (geography)
- [ ] DEA-036 — Source select: Inbound, Outbound, Referral, Partner, Event, Cold Call, LinkedIn — components/deal/DealDetailDrawer.tsx:1835-1850 — dealsApi.patch (source)
- [ ] DEA-037 — "Is this a marketing lead?" checkbox plus a marketing source (Google, Meta, Reddit, ChatGPT, Twitter, Bing, Quora, G2 or LinkedIn Ads; Other; Events). Unticking clears the source — components/deal/DealDetailDrawer.tsx:1853-1885; lib/dealSources.ts:1 — dealsApi.patch (is_marketing_lead, marketing_source)
- [ ] DEA-038 — Marketing source Events: pick the event from the shared event list, with an inline button to edit the list (editor: PIP-096) — components/deal/DealDetailDrawer.tsx:1886-1902 — dealsApi.patch (marketing_source "events:{name}"); eventOptionsApi.list (GET /api/v1/events/options)
- [ ] DEA-039 — Marketing source Other: a free-text description saved on blur — components/deal/DealDetailDrawer.tsx:1903-1914 — dealsApi.patch (marketing_source "other:{text}")
- [ ] DEA-040 — Deal priority P0/P1/P2, colour-coded. The change shows at once and rolls back if the save fails — components/deal/DealDetailDrawer.tsx:1920-1942 — dealsApi.patch (priority_tag)
- [ ] DEA-041 — "Commit to Deal" checkbox (Committed / Not committed) — components/deal/DealDetailDrawer.tsx:1944-1956 — dealsApi.patch (commit_to_deal)
- [ ] DEA-042 — Meeting Booked With seniority: Director, S. Director, AVP, VP, SVP, Head/Chief — components/deal/DealDetailDrawer.tsx:1958-1972 — dealsApi.patch (meeting_booked_with)
- [ ] DEA-043 — Meeting Booked From channel: Email, Call, LinkedIn — components/deal/DealDetailDrawer.tsx:1974-1985 — dealsApi.patch (meeting_booked_from)
- [ ] DEA-044 — Close Date: the real close date, separate from Date of Meeting and never filled in automatically — components/deal/DealDetailDrawer.tsx:1986-1997 — dealsApi.patch (close_date)
- [ ] DEA-045 — Use Case multi-select over 6 product lines. Adding one also adds it to the account's use cases (one-way, additive, best-effort) — components/deal/DealDetailDrawer.tsx:1998-2091, 958-975 — dealsApi.patch (use_case); accountSourcingApi.getCompany (GET /api/v1/account-sourcing/companies/{id}); accountSourcingApi.updateCompany (PUT /api/v1/account-sourcing/companies/{id})

### Overview: Next Step and notes
- [ ] DEA-046 — Next Step text saves on blur when changed. If there's no due date yet, the server sets one 3 business days out — components/deal/DealDetailDrawer.tsx:2097-2125 — dealsApi.patch (next_step)
- [ ] DEA-047 — Next-step due date-time (local input, stored as UTC) with a Due/Overdue chip and Clear. Beacon reminds the owner when it passes — components/deal/DealDetailDrawer.tsx:2126-2151, 3284-3305 — dealsApi.patch (next_step_due_at)
- [ ] DEA-048 — Email Sync CC: shows this deal's plus-address on the shared inbox (inbox+alias@domain) with Copy, so threads CC'd to it map to the deal. A warning shows when shared Gmail sync isn't connected — components/deal/DealDetailDrawer.tsx:2154-2204, 849-854, 1138-1144 — getCachedGmailSync → settingsApi.getGmailSync (GET /api/v1/settings/email-sync)
- [ ] DEA-049 — Tags: type and press Enter to add (no duplicates), × to remove — components/deal/DealDetailDrawer.tsx:2206-2240, 1116-1125 — dealsApi.patch (tags)
- [ ] DEA-050 — Description as rich text (editor: SHL-065 to SHL-068). Legacy plain text still shows; it saves on blur only when changed — components/deal/DealDetailDrawer.tsx:2242-2259; components/RichTextField.tsx:23-91 — dealsApi.patch (description)

### Overview: meeting contacts, stage journey, delete
- [ ] DEA-051 — Meeting Contact list: contacts tagged primary or champion, i.e. who the meeting was booked with. Each shows initials, a name linking to the prospect page, a persona chip, title and email, and an Email (mailto) button. The empty state explains how contacts get here — components/deal/DealDetailDrawer.tsx:2262-2307, 1153-1171 — dealsApi.getContacts (GET /api/v1/deals/{id}/contacts)
- [ ] DEA-052 — Stage Journey lists every stage the deal passed through, with time spent (m/h/d) and a "current" marker. It refetches when the stage changes — components/deal/DealDetailDrawer.tsx:2309-2312, 2846-2878, 856-860 — dealsApi.getStageHistory (GET /api/v1/deals/{id}/stage-history)
- [ ] DEA-053 — "Delete this deal", with an inline confirm and then a browser confirm. It is a soft delete that Settings → Trash can restore (SET-117) (admin) — components/deal/DealDetailDrawer.tsx:2314-2350, 1047-1059 — dealsApi.delete (DELETE /api/v1/deals/{id})

### MEDDPICC tab (`components/deal/MeddpiccPanel.tsx`)
- [ ] DEA-054 — The MEDDPICC tab label shows the deal's score. The panel loads only when the tab is opened, with a "Loading MEDDPICC…" placeholder — components/deal/DealDetailDrawer.tsx:1544, 2353-2380 — —
- [ ] DEA-055 — Score summary: points out of 24 and dimensions scored out of 8. Only dimensions with written evidence count; colour bands at ≥75%, ≥50% and >0 — components/deal/MeddpiccPanel.tsx:118-151 — —
- [ ] DEA-056 — A "Beacon AI used N contacts and M recent signals" note appears when an AI draft exists — components/deal/MeddpiccPanel.tsx:152-156 — —
- [ ] DEA-057 — Flag matrix: forecast category (Commit / Best Case / Pipeline only) with Green/Yellow/Red counts; an 8-row matrix; "Reds to resolve" and "Yellows needing action + date" prompts. Flags come from the server, falling back to levels — components/deal/MeddpiccPanel.tsx:390-494 — —
- [ ] DEA-058 — Eight dimension cards (Metrics, Economic Buyer, Decision Criteria, Decision Process, Paper Process, Identify Pain, Champion, Competition), each with a description and current level chip — components/deal/MeddpiccPanel.tsx:16-25, 197-223 — —
- [ ] DEA-059 — A "Captured detail" box per dimension: change reason, updated time, summary, stakeholder name and title, named entities, tags — components/deal/MeddpiccPanel.tsx:224-293 — —
- [ ] DEA-060 — Beacon AI reasoning per dimension, with a high/medium/low confidence chip — components/deal/MeddpiccPanel.tsx:294-332 — —
- [ ] DEA-061 — Set each dimension's level: Not Started, Identified, Validated, Confirmed — components/deal/MeddpiccPanel.tsx:333-350; components/deal/DealDetailDrawer.tsx:2377 — dealsApi.patch (qualification.meddpicc, merge patch)
- [ ] DEA-062 — "Rep notes and evidence" per dimension, saved on blur only when changed and stamped with updated_at — components/deal/MeddpiccPanel.tsx:351-375; components/deal/DealDetailDrawer.tsx:2378 — dealsApi.patch (qualification.meddpicc_details)
- [ ] DEA-063 — MEDDPICC writes queue one at a time, start from the latest copy of the deal, and send only the changed key (the server merges JSON), so quick edits never overwrite each other — components/deal/DealDetailDrawer.tsx:923-956; components/deal/qualificationWrites.ts:30-65 — dealsApi.patch

### Activity tab
- [ ] DEA-064 — Add an activity note (textarea plus "Add Activity"). The draft stays if saving fails — components/deal/DealDetailDrawer.tsx:2922-2965, 1033-1045 — dealsApi.addComment (POST /api/v1/deals/{id}/activities)
- [ ] DEA-065 — Activity feed with an event count. Each item shows a type icon, the actor (user, Aircall user, source or System) and a timestamp; there is an empty state — components/deal/DealDetailDrawer.tsx:2882-2989, 3002-3069, 729-736 — dealsApi.getActivities (GET /api/v1/deals/{id}/activities)
- [ ] DEA-066 — Email activities show the subject, From/To/CC chips, an AI summary, and a Show/Hide email body toggle — components/deal/DealDetailDrawer.tsx:3071-3232 — —
- [ ] DEA-067 — A "Move to POC?" suggestion appears on emails where the buyer agrees to a POC, only when the deal isn't already in a POC stage. "Yes, move to POC" moves it to POC Agreed; "No" hides the suggestion — components/deal/DealDetailDrawer.tsx:2991-3000, 3136-3197, 2768-2773 — dealsApi.moveStage (PATCH /api/v1/deals/{id}/stage → poc_agreed)
- [ ] DEA-068 — Other items (call, meeting, tl;dv) show their AI summary and plain content — components/deal/DealDetailDrawer.tsx:3234-3249, 3259-3270 — —
- [ ] DEA-069 — Transcript activities show a transcript preview with speaker turns, topics and action items (MTG-111 to MTG-113) — components/deal/DealDetailDrawer.tsx:3251-3257 — —

### Timeline tab (`components/UnifiedTimeline.tsx`)
- [ ] DEA-070 — Unified deal timeline (up to 150 events): an icon per kind, stage ids shown as their labels in title and subtitle, "Logged by", and a timestamp. The same component powers the prospect and company timelines (prospects and accounts inventory) — components/deal/DealDetailDrawer.tsx:2392-2393; components/UnifiedTimeline.tsx:63-91, 143-210 — timelineApi.forDeal (GET /api/v1/deals/{id}/timeline?limit=150); timelineApi.forContact (GET /api/v1/contacts/{id}/timeline); timelineApi.forCompany (GET /api/v1/companies/{id}/timeline)
- [ ] DEA-071 — Timeline filter chips (All, Email, Calls, Meetings, LinkedIn, WhatsApp, Notes, System) and a Refresh button — components/UnifiedTimeline.tsx:17-42, 97-130 — —
- [ ] DEA-072 — Recording and Meeting link buttons on timeline events, opened through safe external links — components/UnifiedTimeline.tsx:184-203 — —

### Emails tab
- [ ] DEA-073 — "Personal inbox threads" mapped to this deal from any rep's connected Gmail, loaded when the tab opens, with Refresh — components/deal/DealDetailDrawer.tsx:825-831, 2394-2420 — personalEmailSyncApi.getThreadsForDeal (GET /api/v1/personal-email-sync/threads/{dealId})
- [ ] DEA-074 — Thread rows show the subject, message count, latest date and whose inbox synced it. Expanding a thread shows each message's sender, time, AI summary, detected intent (e.g. "Stage: x → y") and a 300-character preview — components/deal/DealDetailDrawer.tsx:2526-2611 — —
- [ ] DEA-075 — Reply on a message opens the composer prefilled with To, Cc, a "Re:" subject, the quoted original and Gmail threading headers — components/deal/DealDetailDrawer.tsx:2628-2655 — —
- [ ] DEA-076 — Reply composer: edit To, Cc, Subject and Message, then Send from your own Gmail. The reply stays in the thread and is logged on the deal; required fields are checked and threads reload after sending — components/ReplyComposer.tsx:28-180; components/deal/DealDetailDrawer.tsx:2787-2797 — personalEmailSyncApi.send (POST /api/v1/personal-email-sync/send)
- [ ] DEA-077 — If your Gmail lacks send permission, a "Reply needs Gmail send access" banner appears and Reply becomes "Reconnect Gmail", which goes to Google consent — components/deal/DealDetailDrawer.tsx:832-847, 2493-2510, 2613-2626 — personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status); personalEmailSyncApi.getConnectUrl (GET /api/v1/personal-email-sync/connect)
- [ ] DEA-078 — Compose an email without AI: Follow-up, Recap and Pricing templates fill in the account and AE name. The To picker lists the deal's contacts that have an email; Subject and Body are editable — components/deal/DealDetailDrawer.tsx:1173-1187, 2422-2464 — —
- [ ] DEA-079 — Compose shows whether the CC alias will be included. "Copy draft" copies to the clipboard; "Open composer" launches a mailto: link with the CC alias — components/deal/DealDetailDrawer.tsx:1196-1202, 2465-2490 — —
- [ ] DEA-080 — Loading state, and an empty state that points to Settings → Email Sync to connect Gmail — components/deal/DealDetailDrawer.tsx:2512-2524 — —

### Tasks tab
- [ ] DEA-081 — The deal's task panel, shown inline (internals: TSK-051 to TSK-063). Task changes refetch the deal and its activities — components/deal/DealDetailDrawer.tsx:2381-2391 — tasksApi.* via TaskCenterModal

### Documents tab
- [ ] DEA-082 — Documents list (filename, Drive badge, size, uploader, date), with the count in the tab label — components/deal/DealDetailDrawer.tsx:2667-2678, 2705-2739, 732 — dealsApi.listDocuments (GET /api/v1/deals/{id}/documents)
- [ ] DEA-083 — "+ Upload from computer": one file at a time, stored in the database, with a 20 MB server limit — components/deal/DealDetailDrawer.tsx:2679-2702, 738-749 — dealsApi.uploadDocument (POST /api/v1/deals/{id}/documents, multipart)
- [ ] DEA-084 — "+ Add from Drive" opens the Drive file picker (SHL-070) and links an existing Drive file by reference only — components/deal/DealDetailDrawer.tsx:1206-1214, 762-775, 2688-2694 — dealsApi.linkDriveDocument (POST /api/v1/deals/{id}/documents/drive); driveApi.* via the picker
- [ ] DEA-085 — Clicking a row or the eye icon opens a Drive document in Drive in a new tab (after checking the link), and an uploaded document in the preview modal — components/deal/DealDetailDrawer.tsx:785-793, 2709-2747 — —
- [ ] DEA-086 — Preview modal: PDFs inline, images, text and JSON as plain text, and "No inline preview" for other types. Escape or the backdrop closes it — components/deal/DealDetailDrawer.tsx:1215-1280, 794-816 — dealsApi.fetchDocumentBlob (GET /api/v1/deals/{id}/documents/{docId}/download)
- [ ] DEA-087 — A Download button in the preview saves the file under its original name (authenticated download) — components/deal/DealDetailDrawer.tsx:1238-1245 — dealsApi.downloadDocument (GET /api/v1/deals/{id}/documents/{docId}/download)
- [ ] DEA-088 — The trash icon deletes a document at once, with no confirm; it reappears with a toast if the delete fails — components/deal/DealDetailDrawer.tsx:2748-2755, 751-760 — dealsApi.deleteDocument (DELETE /api/v1/deals/{id}/documents/{docId})

### Account opportunities modal (`components/deal/AccountOpportunitiesModal.tsx`)
- [ ] DEA-089 — "Opportunities" on an account page opens a modal listing every deal on that account, closed ones included, with the count in the title — components/deal/AccountOpportunitiesModal.tsx:18-51, 109-123; pages/AccountSourcingCompanyDetail.tsx:2012-2018 — dealsApi.listAll (GET /api/v1/deals/?company_id={id}, all pages); getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all)
- [ ] DEA-090 — Each deal card shows name, stage label, value with currency, owner, SDR, close date (close date or meeting date) and next step — components/deal/AccountOpportunitiesModal.tsx:136-149 — —
- [ ] DEA-091 — "View full deal" opens the full deal drawer in place. Edits update the card; moving the deal to another account or deleting it removes the card; closing returns to the list — components/deal/AccountOpportunitiesModal.tsx:59-107, 150-154 — dealsApi.get (GET /api/v1/deals/{id})
- [ ] DEA-092 — Loading, empty ("Use Add to Deal on the account page") and error-with-"Try again" states. Escape, the backdrop or X closes the modal, and the account reloads on close — components/deal/AccountOpportunitiesModal.tsx:110-135; pages/AccountSourcingCompanyDetail.tsx:2796-2804 — —
- [ ] DEA-093 — The full-deal view opened from Opportunities sits above the mobile bottom nav, with compact padding at ≤480 px (mobile) — components/deal/account-opportunities.css:39-44 — —

### Deal picker (`components/SearchableDealSelect.tsx`)
- [ ] DEA-094 — Searchable deal picker, used when linking a meeting to a deal: filter by deal, account or stage, optionally scoped to one account; a "No deal" option; up to 50 results; loading, error and empty states — components/SearchableDealSelect.tsx:26-209; pages/Meetings.tsx:1016 — dealsApi.listAll (GET /api/v1/deals/?company_id=…, all pages)
- [ ] DEA-095 — A preselected deal's name shows before the list has loaded — components/SearchableDealSelect.tsx:50-58 — dealsApi.get (GET /api/v1/deals/{id})

## Meetings and pre-meeting

### Routes and entry points
- [ ] MTG-001 — `/meetings` and `/pre-meeting-assistance` open the same pre-meeting prep list. The sidebar and mobile nav link to `/meetings` — App.tsx:148 — —
- [ ] MTG-002 — `/meetings/manage` opens the meetings table. No nav item links to it; it is reached from the top-bar quick-create "Meeting" entry (`?new=meeting`) or by typing the URL — App.tsx:149; components/layout/Layout.tsx:178 — —
- [ ] MTG-003 — `/meetings/:id` opens meeting detail. The page remounts for each id, so a load still running for another meeting can't overwrite it — pages/MeetingDetail.tsx:467 — meetingsApi.get (GET /api/v1/meetings/{id})

### Pre-meeting list (`pages/PreMeetingAssistance.tsx`)
- [ ] MTG-004 — "Next up" spotlight: a countdown (within the hour / in Xh / in Xd), the title, the date, and Brief ready or Brief needed. Clicking it jumps to that meeting's card through the `/meetings#<id>` anchor — pages/PreMeetingAssistance.tsx:970 — URL #{meetingId}
- [ ] MTG-005 — With no next meeting, three counter pills show instead: "N upcoming", "N intel ready", "N need intel". They come from count-only queries that respect the rep and internal filters — pages/PreMeetingAssistance.tsx:937 — meetingsApi.listPaginated (GET /api/v1/meetings/?limit=1&status=scheduled&temporal_status=upcoming&has_intel=…&exclude_closed_pipeline=true)
- [ ] MTG-006 — "Unlinked upcoming meetings" monitor: counts of customer meetings in the next 24 h with no account, no deal, no intel, or no brief recipient — pages/PreMeetingAssistance.tsx:1015 — meetingsApi.prepMonitor (GET /api/v1/meetings/prep-monitor?window_hours=24)
- [ ] MTG-007 — The monitor lists up to 8 unlinked meetings, tagged "needs account" or "needs deal", each with a "Review" link to its detail page. With none, it shows a green "No unlinked customer meetings" state — pages/PreMeetingAssistance.tsx:1028 — —
- [ ] MTG-008 — "Add account" on a meeting without an account opens Account Sourcing's new-company form, prefilled with a company name parsed from the meeting title, and returns to the meeting afterwards — pages/PreMeetingAssistance.tsx:1030 — URL /account-sourcing?new=company&name=…&returnTo=/meetings#{id}
- [ ] MTG-009 — Free-text search across title, linked company name and attendee names and emails, debounced 250 ms, with a clear (×) button — pages/PreMeetingAssistance.tsx:1068 — meetingsApi.listPaginated (q=)
- [ ] MTG-010 — Status single-select: Upcoming (default), Past (completed and overdue), Overdue, Completed, Cancelled — pages/PreMeetingAssistance.tsx:1094 — meetingsApi.listPaginated (status=, temporal_status=)
- [ ] MTG-011 — Rep multi-select with an "Unassigned" option; it defaults to the signed-in user ("my upcoming") (admin) — pages/PreMeetingAssistance.tsx:1107 — getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all); meetingsApi.listPaginated (assignee_id=, assignee_unassigned=true)
- [ ] MTG-012 — When a superadmin is viewing, other superadmins (the developers) are left out of the Rep filter options (superadmin) — pages/PreMeetingAssistance.tsx:599 — —
- [ ] MTG-013 — If the default "my upcoming" view comes back empty, the Rep filter is cleared once per visit so all reps show (admin) — pages/PreMeetingAssistance.tsx:670 — —
- [ ] MTG-014 — An "Internal" toggle switches to internal-only meetings, where every attendee is internal. Internal meetings are hidden by default — pages/PreMeetingAssistance.tsx:1122 — meetingsApi.listPaginated (internal_scope=only|exclude)
- [ ] MTG-015 — A "More filters" disclosure, with a badge counting active filters, reveals Intel (Intel ready / No intel yet), Type (discovery, demo, poc, qbr, other) and Link (Linked / Needs review) — pages/PreMeetingAssistance.tsx:1147, 1179 — meetingsApi.listPaginated (has_intel=, meeting_type=, link_state=)
- [ ] MTG-016 — "Reset" appears when filters differ from the default; it restores Upcoming and clears rep, intel, type, link and internal — pages/PreMeetingAssistance.tsx:1170 — —
- [ ] MTG-017 — Filter dropdowns have a search box, checkbox options and a clear (×) that also works with Enter. They close on an outside click — pages/PreMeetingAssistance.tsx:377 — —
- [ ] MTG-018 — The prep view (any status except Past or Completed) hides meetings on closed or customer accounts and recurring cadences (standups, account syncs, 1:1s, catch-ups) — pages/PreMeetingAssistance.tsx:634 — meetingsApi.listPaginated (exclude_closed_pipeline=true)
- [ ] MTG-019 — Non-admins see only meetings they own or synced, or whose linked deal or account is assigned to them. The server enforces this (AE/SDR) — app/api/v1/endpoints/meetings.py:111 — GET /api/v1/meetings/
- [ ] MTG-020 — A meeting card opens `/meetings/:id`. It shows: title, company and type; a "Needs review" badge when the account or deal is missing; the date and a countdown badge (Xh away / < 2 hrs / overdue / Just ended / Completed / Cancelled); Intel ready or No intel; "Sent" once the pre-meeting intel email has gone out; a coloured left edge — pages/PreMeetingAssistance.tsx:255 — companiesApi.get (GET /api/v1/companies/{id}); dealsApi.get (GET /api/v1/deals/{id})
- [ ] MTG-021 — The card shows the rep's name: the deal owner, else the account owner, else the calendar owner. This is the same order that decides who receives the brief (admin) — pages/PreMeetingAssistance.tsx:792, 1251 — —
- [ ] MTG-022 — Sorted soonest first, or most recent first when Past or Completed is chosen, with the result count and sort label shown — pages/PreMeetingAssistance.tsx:898, 1238 — meetingsApi.listPaginated (order=asc|desc)
- [ ] MTG-023 — Pagination: 25 per page, with Previous/Next and "Page X of Y". Any filter change goes back to page 1 — pages/PreMeetingAssistance.tsx:1265 — meetingsApi.listPaginated (skip=, limit=25)
- [ ] MTG-024 — Loading skeleton; a "Couldn't load meetings" panel with Retry; separate empty states for no meetings at all and for no matches — pages/PreMeetingAssistance.tsx:1214 — —
- [ ] MTG-025 — On narrow screens the filter bar stacks into full-width controls and the card grids drop to one column (mobile) — pages/PreMeetingAssistance.tsx:909 — —

### Meetings table (`pages/Meetings.tsx`, `/meetings/manage`)
- [ ] MTG-026 — Opening with `?new=meeting` opens the Create Meeting modal and removes the param — pages/Meetings.tsx:361 — URL ?new=meeting
- [ ] MTG-027 — Search across title, company and attendee, debounced 250 ms, with a clear button — pages/Meetings.tsx:556 — meetingsApi.listPaginated (q=)
- [ ] MTG-028 — Status multi-select: Upcoming (default), Overdue, Completed, Cancelled — pages/Meetings.tsx:596 — meetingsApi.listPaginated (status=, temporal_status=)
- [ ] MTG-029 — Rep multi-select including "Unassigned". When a superadmin is viewing, superadmins are hidden from it (admin) — pages/Meetings.tsx:607 — getCachedUsers (GET /api/v1/auth/users/all)
- [ ] MTG-030 — Defaults to the viewer's own upcoming meetings, and widens once to all reps if that is empty. This applies to every role, but the server still limits non-admins to their own meetings — pages/Meetings.tsx:422 — —
- [ ] MTG-031 — Internal-only toggle — pages/Meetings.tsx:620 — meetingsApi.listPaginated (internal_scope=)
- [ ] MTG-032 — "More filters", with an active count, reveals Type, Link (Linked / Needs review) and an "Imported" window by sync time (any, last hour, 24 h, 7 days) — pages/Meetings.tsx:645, 693 — meetingsApi.listPaginated (meeting_type=, link_state=, synced_after=)
- [ ] MTG-033 — "Reset" clears every filter, including status, search and the internal toggle — pages/Meetings.tsx:664 — —
- [ ] MTG-034 — Count chip ("N meetings" or "N shown"). Its tooltip explains that the automatic pre-meeting brief goes to the rep 12 hours before the call — pages/Meetings.tsx:677 — —
- [ ] MTG-035 — Table columns: Title (links to detail), Company, Type, Scheduled, Status, Prep, Added by, Score — pages/Meetings.tsx:743 — meetingsApi.listPaginated (GET /api/v1/meetings/)
- [ ] MTG-036 — Title badges: "Internal" with a tooltip, and "Needs review", whose tooltip names what's missing and says to use Re-link — pages/Meetings.tsx:781 — —
- [ ] MTG-037 — Company cell: the account name; "—" for internal meetings; otherwise a "+ Link company" shortcut to the meeting detail — pages/Meetings.tsx:836 — companiesApi.get (GET /api/v1/companies/{id})
- [ ] MTG-038 — The Scheduled cell flags "Invalid date". The status chip shows timing: Starts soon, Xh/Xd away, Xh/Xd overdue, Completed, Cancelled, or No date set. Overdue rows get a red left border — pages/Meetings.tsx:855, 771 — —
- [ ] MTG-039 — Prep cell: "Brief ready" when research, a pre-brief or a demo strategy exists; "Link needed" when the account or deal is missing — pages/Meetings.tsx:865 — —
- [ ] MTG-040 — Added-by cell: a source badge (Google Calendar, Manual entry, tl;dv, Fireflies), the syncing user's name and email, and a relative time — pages/Meetings.tsx:874 — authApi.listUsers (GET /api/v1/auth/users) for non-admins; getCachedUsers for admins
- [ ] MTG-041 — The Score cell shows the stored post-meeting score (meeting_score), or "-" — pages/Meetings.tsx:931 — —
- [ ] MTG-042 — Loading skeleton, with separate empty states for "No meetings scheduled" and "No meetings match these filters" — pages/Meetings.tsx:736, 939 — —
- [ ] MTG-043 — Pagination: 25 per page, with Previous/Next and "Page X of Y"; it resets on filter change — pages/Meetings.tsx:955 — meetingsApi.listPaginated (skip=, limit=25)
- [ ] MTG-044 — At ≤768 px the filter bar stacks, and the table either scrolls sideways or renders as labelled stacked cards (mobile) — pages/Meetings.tsx:529; index.css:2333 — —

### Create Meeting modal (`pages/Meetings.tsx`)
- [ ] MTG-045 — "New Meeting" opens the Create Meeting modal; it closes on an overlay click, X or Cancel — pages/Meetings.tsx:684, 983 — —
- [ ] MTG-046 — The meeting title is required, with an inline error when it's empty — pages/Meetings.tsx:495 — —
- [ ] MTG-047 — An optional company picker searches the whole workspace (picker: PIP-099). Changing the company clears the deal and the attendees — pages/Meetings.tsx:1008 — SearchableCompanySelect
- [ ] MTG-048 — An optional deal picker, filtered to the chosen company and showing stage labels (picker: DEA-094). Choosing a deal first fills in its account — pages/Meetings.tsx:1016 — SearchableDealSelect
- [ ] MTG-049 — Meeting type select (discovery, demo, poc, qbr, other) and a local date-time picker; the time is saved as UTC — pages/Meetings.tsx:1034, 1056 — —
- [ ] MTG-050 — An attendee checklist built from the selected company's contacts (name, title or persona) with an "N selected" count. A message shows when the company has no contacts yet — pages/Meetings.tsx:1064 — contactsApi.listAllForCompany (GET /api/v1/contacts/?company_id=)
- [ ] MTG-051 — Create saves the meeting with its attendees. The server then: returns the existing meeting instead of making a duplicate, when the title matches within 2 hours and an attendee or the account is shared; flags internal meetings automatically; assigns a call level — pages/Meetings.tsx:493 — meetingsApi.create (POST /api/v1/meetings/)

### Meeting detail (`pages/MeetingDetail.tsx`, `/meetings/:id`): header and hero
- [ ] MTG-052 — "Back to Deal" opens the deal drawer on the pipeline (`/pipeline?deal=`) when a deal is linked; otherwise the button reads "Back to Meetings" — pages/MeetingDetail.tsx:893 — —
- [ ] MTG-053 — A chip showing status · meeting type — pages/MeetingDetail.tsx:904 — —
- [ ] MTG-054 — Delete the meeting after a browser confirm ("cannot be undone"), then go back to the deal or `/meetings` — pages/MeetingDetail.tsx:905 — meetingsApi.delete (DELETE /api/v1/meetings/{id})
- [ ] MTG-055 — A partial-load banner names what failed (account, stakeholders, signals) with Retry. A "Meeting not found" or load-error state has Retry too — pages/MeetingDetail.tsx:919, 821 — —
- [ ] MTG-056 — The hero shows the title, the linked account (opens `/account-sourcing/:id`), the company domain as an external link, a "No company linked" warning, and the scheduled date (invalid dates highlighted) — pages/MeetingDetail.tsx:933 — companiesApi.get (GET /api/v1/companies/{id})
- [ ] MTG-057 — A "tl;dv recording" link, shown only for tl;dv meetings. Each click fetches a fresh signed URL and opens it in a new tab; errors show inline and can be clicked to retry — pages/MeetingDetail.tsx:958; components/meetings/TldvRecordingLink.tsx:32 — meetingsApi.getRecordingUrl (GET /api/v1/meetings/{id}/recording-url)
- [ ] MTG-058 — Readiness chips (✓ or !) for Account, Deal, Intel and Story — pages/MeetingDetail.tsx:966 — —
- [ ] MTG-059 — Short status messages such as "Web intel saved ✓" or "Filled N gaps ✓", which clear after 3 s — pages/MeetingDetail.tsx:980, 619 — —
- [ ] MTG-060 — A "Create with Zippy" dropdown with meeting prompts (MOM, PoC Kickoff, Business Proposal), each prefilled with the account, date and type (ZIP-063) — pages/MeetingDetail.tsx:991 — ZippyDocDropdown → zippyApi.send

### Meeting detail: call level (`components/meetings/CallLevelCard.tsx`)
- [ ] MTG-061 — Call-level card (SOP stage 04): L1/L2/L3, or "Not classified"; whether an AE set it or it was suggested from the invite; the number of external attendees, and how many have a title on record — components/meetings/CallLevelCard.tsx:90; pages/MeetingDetail.tsx:1017 — —
- [ ] MTG-062 — Set the level with the L1/L2/L3 buttons; tooltips give the audience and how to run the call. The choice is stamped as manual, so later syncs won't change it — components/meetings/CallLevelCard.tsx:117 — meetingsApi.setCallLevel (PUT /api/v1/meetings/{id}/call-level)
- [ ] MTG-063 — The "Auto" button clears a manual level and returns to the automatic classification — components/meetings/CallLevelCard.tsx:134 — meetingsApi.setCallLevel (PUT /api/v1/meetings/{id}/call-level {level:null})
- [ ] MTG-064 — Guidance for the chosen level: Audience, "Run it as", the mandatory next step, and the classifier's rationale — components/meetings/CallLevelCard.tsx:148 — —
- [ ] MTG-065 — A low-confidence warning ("an SVP+ could be attending"), and a note when the invite now reads as a different level than the AE chose — components/meetings/CallLevelCard.tsx:162, 177 — —
- [ ] MTG-066 — Internal meetings show a plain "no client audience" note instead of the picker. Save errors show inline — components/meetings/CallLevelCard.tsx:57 — —

### Meeting detail: prep checklist and company/deal linking
- [ ] MTG-067 — "Rep prep checklist" X/4 (account, deal, intel, story). A missing account offers Link and Add (Account Sourcing deep link); a missing deal offers Link — pages/MeetingDetail.tsx:1023 — URL /account-sourcing?new=company&name=…&returnTo=/meetings/{id}
- [ ] MTG-068 — A "Next best action" panel walks the rep through link account → attach deal → run intel → review prep — pages/MeetingDetail.tsx:1047 — —
- [ ] MTG-069 — A "Possible company mismatch" banner appears when the title names a different known company. It offers "Re-link correctly" and "Unlink"; Unlink also locks the meeting against calendar re-linking. It only checks the companies the link panel has loaded — pages/MeetingDetail.tsx:1073, 747 — meetingsApi.update (PUT /api/v1/meetings/{id} {company_id:null, deal_id:null, manually_linked:true})
- [ ] MTG-070 — "Link Company / Deal" (labelled "Re-link" once linked) opens an inline linking panel — pages/MeetingDetail.tsx:985, 669 — accountSourcingApi.listCompaniesPaginated (GET /api/v1/account-sourcing/companies?limit=50); dealsApi.listAll (GET /api/v1/deals/)
- [ ] MTG-071 — Company search by name or domain, run on the server with a 180 ms debounce. The top 8 show, plus a "— No company —" option that clears the link — pages/MeetingDetail.tsx:1128, 687 — accountSourcingApi.listCompaniesPaginated (q=)
- [ ] MTG-072 — Deal search filtered to the selected company, showing account · stage label. Choosing a deal also sets its company — pages/MeetingDetail.tsx:1151 — —
- [ ] MTG-073 — Save sends only the links that changed, and a manual edit locks the link against calendar sync. Cancel closes the panel — pages/MeetingDetail.tsx:1174, 726 — meetingsApi.update (PUT /api/v1/meetings/{id})
- [ ] MTG-074 — "Unlink all" removes both the company and the deal link — pages/MeetingDetail.tsx:1186 — meetingsApi.update (PUT /api/v1/meetings/{id})

### Meeting detail: attendees
- [ ] MTG-075 — "Manage Attendees" opens an editor listing saved attendees (name, title, email), each with a remove (×). This editor is the only place saved attendees are shown — pages/MeetingDetail.tsx:982, 1201 — —
- [ ] MTG-076 — Add attendees by clicking chips for the linked company's contacts — pages/MeetingDetail.tsx:1237 — contactsApi.listAllForCompany (GET /api/v1/contacts/?company_id=)
- [ ] MTG-077 — "Save Attendees" also adds any new attendees to the meeting's deal as deal contacts (role "attendee") and reports how many it linked — pages/MeetingDetail.tsx:794 — meetingsApi.update (PUT /api/v1/meetings/{id}); dealsApi.getContacts (GET /api/v1/deals/{id}/contacts); dealsApi.addContact (POST /api/v1/deals/{id}/contacts)

### Meeting detail: intel, research and prep content
- [ ] MTG-078 — Four stat cards: Committee Coverage % (green at ≥75%), Stakeholders, Why Now signals, Signals — pages/MeetingDetail.tsx:1269 — —
- [ ] MTG-079 — Every section collapses from its header, and some show count badges. Hunter contacts, Google News, Website analysis, Company Signals and Battlecards start collapsed — pages/MeetingDetail.tsx:322 — —
- [ ] MTG-080 — Meeting Prep → Company: fact chips: HQ, Region, Industry, Vertical, Employees, Funding, ARR, ICP score and tier, Ownership; description and tech stack; PE, VC and strategic investors — pages/MeetingDetail.tsx:1295 — —
- [ ] MTG-081 — Sales Prep cards from company and ICP research: Open With This, Beacon Angle, Why Now, Account Thesis, Pain Points to Address, Talking Points — pages/MeetingDetail.tsx:1356 — —
- [ ] MTG-082 — Signals block: number of roles hiring ("buying signal"), the latest funding, and up to 4 "In Evaluation" competitors — pages/MeetingDetail.tsx:1438 — —
- [ ] MTG-083 — "Contacts Found" from cached Hunter data (top 6): seniority, department, title, email, LinkedIn, phone — pages/MeetingDetail.tsx:1473 — —
- [ ] MTG-084 — Firmographics from Hunter (size, revenue, country, founded, type), technologies, and LinkedIn/Twitter links — pages/MeetingDetail.tsx:1515 — —
- [ ] MTG-085 — Recent News: the top 4 cached Google News items, opening in a new tab — pages/MeetingDetail.tsx:1560 — —
- [ ] MTG-086 — Research gaps load in the background and show as chips. "Research More (N)" fetches only the missing data and reports "Filled N gaps ✓" or "Nothing new found" (perm:run_pre_meeting_intel, enforced by the server) — pages/MeetingDetail.tsx:1602, 629 — meetingsApi.getResearchGaps (GET /api/v1/meetings/{id}/research-gaps); meetingsApi.researchMore (POST /api/v1/meetings/{id}/research-more)
- [ ] MTG-087 — A "Full Web Intel" shortcut sits in the research call-to-action while intel has never been run — pages/MeetingDetail.tsx:1608 — meetingsApi.runIntelligence (POST /api/v1/meetings/{id}/intelligence)
- [ ] MTG-088 — Run / Re-run Web Intel covers the website, news, Hunter, signals, competitors, attendee intel and an AI briefing. It's disabled until an account is linked; clicking without one prompts the rep and opens linking (perm:run_pre_meeting_intel, enforced by the server) — pages/MeetingDetail.tsx:986, 605 — meetingsApi.runIntelligence (POST /api/v1/meetings/{id}/intelligence)
- [ ] MTG-089 — "Sales Briefing" (pre-call): the AI executive briefing, split into one card per "##" section — pages/MeetingDetail.tsx:1622, 291 — —
- [ ] MTG-090 — Meeting Readiness → Committee Coverage: the share of the buying group covered, chips for covered roles, and "Missing: <role>" chips — pages/MeetingDetail.tsx:1628 — —
- [ ] MTG-091 — Meeting Readiness → Why Now signal cards with Source links — pages/MeetingDetail.tsx:1660 — —
- [ ] MTG-092 — Stakeholder Focus cards: persona pill (Buyer, Champion, Tech Eval, Unknown), status, title, LinkedIn, likely focus, talk track and questions to ask. A note says whether they come from saved attendees or recommendations — pages/MeetingDetail.tsx:1680 — —
- [ ] MTG-093 — Recommended Meeting Plan list — pages/MeetingDetail.tsx:1746 — —
- [ ] MTG-094 — Account Intelligence with no account linked offers "Link existing" and "Add in Account Sourcing" (prefilled, and it returns to the meeting) — pages/MeetingDetail.tsx:1765 — URL /account-sourcing?new=company&name=…&returnTo=/meetings/{id}
- [ ] MTG-095 — Account metric cards: Industry, Employees, ARR Estimate (USD), Funding Stage, ICP Score (tier), DAP tool detected — pages/MeetingDetail.tsx:1777 — —
- [ ] MTG-096 — "From ICP Research" snapshot: conversation starter, Beacon angle, pain points, talking points, why-now summary — pages/MeetingDetail.tsx:1796 — —
- [ ] MTG-097 — Tech Stack tags, and Company Background (summary, extract, founded year, Source link) — pages/MeetingDetail.tsx:1841, 1857 — —
- [ ] MTG-098 — "Recent News & Signals" and "Company Milestones" from web research, opening in new tabs — pages/MeetingDetail.tsx:1880, 1902 — —
- [ ] MTG-099 — A prompt to "Run Web Intel" before any run, and a "No public web results" message after an empty run — pages/MeetingDetail.tsx:1924, 1933 — meetingsApi.runIntelligence
- [ ] MTG-100 — "Stakeholders / Attendees" lists the linked account's contacts (not the meeting's attendees) with persona pill, title, email and LinkedIn. The empty state points to the account's "Find Contacts" — pages/MeetingDetail.tsx:1945 — contactsApi.listAllForCompany (GET /api/v1/contacts/?company_id=)
- [ ] MTG-101 — Hunter.io discovered contacts: the company's email pattern, and contacts with a confidence % and LinkedIn — pages/MeetingDetail.tsx:1999 — —
- [ ] MTG-102 — Buying Intent Signals in three columns (Hiring, Funding, Growth), each with a hint — pages/MeetingDetail.tsx:2037 — —
- [ ] MTG-103 — Google News Headlines with source and date — pages/MeetingDetail.tsx:2072 — —
- [ ] MTG-104 — Website Deep Analysis as key/value cards — pages/MeetingDetail.tsx:2097 — —
- [ ] MTG-105 — Competitive Landscape: web and ICP competitors merged and de-duplicated (up to 6), linked when the URL is safe — pages/MeetingDetail.tsx:2116 — —
- [ ] MTG-106 — Demo Strategy & Story Lineup: up to six cards parsed from AI text (Opening Hook, Discovery Question, Story Lineup, Key Differentiation, Objection Handling, Next Step) — pages/MeetingDetail.tsx:2147, 236 — —
- [ ] MTG-107 — "Create Story & Pre-Intel" and "Regenerate Story" need a linked account; without one, a "Link account" prompt shows (perm:run_pre_meeting_intel, enforced by the server) — pages/MeetingDetail.tsx:2168, 274, 649 — meetingsApi.generateDemoStrategy (POST /api/v1/meetings/{id}/demo-strategy)
- [ ] MTG-108 — Company Signals: up to 8, each with a dot coloured by type (funding, PR, jobs, review, LinkedIn, news) — pages/MeetingDetail.tsx:2178, 531 — signalsApi.getCompanySignals (GET /api/v1/signals/company/{id})
- [ ] MTG-109 — Relevant Battlecards (category, title, summary) returned by the intel run, read-only — pages/MeetingDetail.tsx:2199 — —
- [ ] MTG-110 — An inline error line when an intel, story or research action fails, for example when the server denies permission — pages/MeetingDetail.tsx:2216 — —

### Transcript preview (`components/activity/TranscriptPreview.tsx`, embedded in the deal drawer)
- [ ] MTG-111 — Transcript card for transcript activities (tl;dv and similar). It splits "Speaker: text" lines into turns and merges consecutive turns by the same speaker — components/activity/TranscriptPreview.tsx:25; components/deal/DealDetailDrawer.tsx:3252 — —
- [ ] MTG-112 — Collapsed view: a two-line preview of the first turns, "N more transcript turns hidden", and up to 3 action items — components/activity/TranscriptPreview.tsx:100, 119 — —
- [ ] MTG-113 — "Show transcript" / "Show full transcript" / "Collapse" toggle. Expanded, it shows up to 6 topic chips, up to 6 action items and every speaker turn — components/activity/TranscriptPreview.tsx:90, 143 — —

## Tasks

### Entry points and badge
- [ ] TSK-001 — Open `/tasks` from the sidebar, the mobile nav or the global-search "Open Tasks" quick action. The top-bar "New → Task" link goes to `/tasks?new=task`, which opens the New task modal straight away — pages/Tasks.tsx:639; components/layout/Layout.tsx:179; components/layout/GlobalSearchModal.tsx:82 — URL ?new=task
- [ ] TSK-002 — The sidebar "Tasks" item shows a badge counting my open tasks, only on records I can see. It refreshes every 60 s while the tab is visible and again when the tab regains focus — components/layout/Sidebar.tsx:114 — tasksApi.countOpen (GET /api/v1/tasks/count)

### Tasks page (`/tasks`, desktop workspace)
- [ ] TSK-003 — Load the queue: every open task plus the latest closed ones, manual tasks only. The server hides tasks on records I can't see and sorts open tasks by priority, then by last update — pages/Tasks.tsx:747 — tasksApi.workspace (GET /api/v1/tasks/workspace)
- [ ] TSK-004 — A "New Task" button opens the New task modal — pages/Tasks.tsx:1152 — —
- [ ] TSK-005 — Header chips show "N open" (open manual tasks) and "N completed" — pages/Tasks.tsx:1156 — —
- [ ] TSK-006 — Metric cards for Open now, Completed, Overdue and Due today, counted from the loaded set. They show "—" until the first load finishes — pages/Tasks.tsx:1168 — —
- [ ] TSK-007 — A priority-guide banner explains P0/P1 (urgent), P2 (important) and P3/low — pages/Tasks.tsx:1181 — —
- [ ] TSK-008 — Switch between the Manual and Sequences views. Manual leaves out sequence-step tasks; Sequences shows only cadence tasks — pages/Tasks.tsx:1197 — tasksApi.workspace source=cadence; URL ?view=sequences
- [ ] TSK-009 — Switch between My Queue and Team Queue, which shows every teammate's tasks. Header copy differs for admins and reps; the server returns 403 to non-admins (admin) — pages/Tasks.tsx:1222 — tasksApi.workspace scope=team; URL ?scope=team
- [ ] TSK-010 — Status filter: Open only, Completed, Dismissed or All statuses. It filters the loaded set in the browser — pages/Tasks.tsx:1251 — URL ?status=
- [ ] TSK-011 — Record-type filter: All, Deals, Prospects or Companies — pages/Tasks.tsx:1257 — tasksApi.workspace entity_type; URL ?entity=
- [ ] TSK-012 — Sequence filter, shown in the Sequences view only, narrows the list to one sequence template — pages/Tasks.tsx:1263 — sequencesApi.list (GET /api/v1/sequences); tasksApi.workspace sequence_id; URL ?sequence=
- [ ] TSK-013 — Due filter: All, Overdue, Due today, Due tomorrow, Due this week, Upcoming later or No due date. Buckets use the local calendar day — pages/Tasks.tsx:1271 — URL ?due=
- [ ] TSK-014 — Filter by deal with type-ahead search (2+ characters, 220 ms debounce, up to 8 deals): picking a deal resets the record-type filter; the server also matches tasks whose payload names that deal; a clear (X) button removes the filter; a deal opened from a deep link gets its label from the loaded rows — pages/Tasks.tsx:1280 — globalSearchApi.search (GET /api/v1/search/global?q=); tasksApi.workspace deal_id; URL ?deal=
- [ ] TSK-015 — Every filter is kept in the URL: status, entity, due, scope, deal, view, sequence and new. A legacy `?type=` parameter is stripped — pages/Tasks.tsx:661 — URL query params
- [ ] TSK-016 — States: a loading skeleton, a "Couldn't load tasks" panel with Retry, and the empty state "No tasks match these filters" — pages/Tasks.tsx:1324 — —
- [ ] TSK-017 — Client-side pagination at 25 per page: "Showing X–Y of Z" with Previous and Next. It resets to page 1 whenever a filter changes — pages/Tasks.tsx:831, 1359 — —
- [ ] TSK-018 — "Load older" closed history: when the status filter isn't Open, it shows "latest N of M closed tasks" and fetches the next page from the server, 200 at a time by default — pages/Tasks.tsx:767, 1399 — tasksApi.workspace closed_offset (X-Beacon-Closed-Total header)

### Task row and expanded card (`TaskWorkspaceCard`)
- [ ] TSK-019 — The compact row shows the status chip, priority, title · record name, a "Sequence · Step N" chip, the due badge and the assignee. Click, Enter or Space expands it in place — pages/Tasks.tsx:345 — —
- [ ] TSK-020 — Due badge: "Overdue by N days" (red), "Due today" (amber), "Due tomorrow", "Due this week" (within 7 days), "Upcoming" or "No due date". Completed tasks show the exact due date instead — pages/Tasks.tsx:224 — —
- [ ] TSK-021 — The row checkbox completes a manual task. Open sequence steps show an inactive box with the tooltip "Complete this step by logging the call/email/LinkedIn below" — pages/Tasks.tsx:362 — tasksApi.update (PATCH /api/v1/tasks/{id})
- [ ] TSK-022 — Expanded details: type, record-type and source chips (manual, cadence, clickup_import…); a link to the deal, prospect or company, with its subtitle; the description; updated, due, assignee and created-by details — pages/Tasks.tsx:412 — —
- [ ] TSK-023 — Reschedule with an inline date picker; Enter or blur saves and Esc cancels. Timed tasks keep their time of day; date-only tasks become due at the end of the new local day — pages/Tasks.tsx:449; components/tasks/taskDue.ts:61 — tasksApi.update (PATCH /api/v1/tasks/{id}) due_at
- [ ] TSK-024 — Delete a task after a browser confirm. Only the task's creator or an admin can delete. Deleting an open sequence step also ends its enrollment on the server (owner/admin) — pages/Tasks.tsx:465, 929 — tasksApi.remove (DELETE /api/v1/tasks/{id})
- [ ] TSK-025 — Outcome log box with quick templates: "Call outcome" and "Email follow-up", plus one context template picked from the title, description or deal type ("Forecast hygiene", "Meeting follow-up" or "Deal next step") — pages/Tasks.tsx:513, 85 — —
- [ ] TSK-026 — Complete (open manual tasks that aren't sequence steps) posts the outcome text as an "Outcome: …" comment, then marks the task completed — pages/Tasks.tsx:541, 889 — tasksApi.addComment (POST /api/v1/tasks/{id}/comments); tasksApi.update status=completed
- [ ] TSK-027 — Dismiss an open manual task — pages/Tasks.tsx:543 — tasksApi.update status=dismissed
- [ ] TSK-028 — Comments: a thread with author and timestamp, "Use <template>" quick-fill buttons, and Add comment, disabled while the box is empty — pages/Tasks.tsx:551, 880 — tasksApi.addComment
- [ ] TSK-029 — Only the assignee or an admin can complete, dismiss, reschedule or comment. The server enforces this; the UI still shows the buttons and shows the error as a toast (owner/admin) — app/api/v1/endpoints/tasks.py:580 — PATCH /api/v1/tasks/{id}; POST /api/v1/tasks/{id}/comments
- [ ] TSK-030 — Sequence-step tasks show their step's action button (TSK-039 to TSK-050) — pages/Tasks.tsx:438 — —

### New task modal (Tasks page)
- [ ] TSK-031 — New task modal with Title, Record type (Deal, Prospect or Company), Record, Priority (Medium, High or Low; default Medium), Due date and Description. Cancel, X or a backdrop click closes it — pages/Tasks.tsx:1427 — URL ?new=task
- [ ] TSK-032 — The record picker searches records of the chosen type (2+ characters, 220 ms debounce, top 6). Changing the type clears the selection — pages/Tasks.tsx:689, 1466 — globalSearchApi.search (GET /api/v1/search/global?q=)
- [ ] TSK-033 — Create task needs a title and a record, and always assigns the task to me; the modal has no assignee field. A date-only due date becomes the end of that local day. Double submits are blocked — pages/Tasks.tsx:900 — tasksApi.create (POST /api/v1/tasks/)

### Tasks page on phone and tablet (≤1080 px)
- [ ] TSK-034 — Only a "My tasks" list renders: my open tasks sorted overdue → today → tomorrow → this week → upcoming → no date, then by due time. The header reads "N open · N overdue · N due today" (mobile) — pages/Tasks.tsx:957, 1041 — tasksApi.workspace scope=mine
- [ ] TSK-035 — Manual / Sequences toggle in the mobile header (mobile) — pages/Tasks.tsx:1047 — tasksApi.workspace source=cadence
- [ ] TSK-036 — Mobile card: due badge, priority, title and record link, with one call to action, either "Mark complete" or the sequence step's own action button (mobile) — pages/Tasks.tsx:1083 — tasksApi.addComment; tasksApi.update
- [ ] TSK-037 — Mobile states: "Loading tasks…", "Couldn't load your tasks" with Retry, and "You're all caught up." (mobile) — pages/Tasks.tsx:1064 — —
- [ ] TSK-038 — At this width the desktop filters (team queue, record type, deal, sequence) don't apply, and creating tasks and pagination are desktop-only (mobile) — pages/Tasks.tsx:747, 201 — —

### Sequence step actions (`CadenceStepAction`, `LogEmailDialog`, `LogLinkedInDialog`)
- [ ] TSK-039 — Call step, "Log call": loads the prospect and opens the prospect call-disposition drawer (prospects inventory). Saving advances the sequence step and reloads the list — components/CadenceStepAction.tsx:73, 96 — contactsApi.get (GET /api/v1/contacts/{id}); the drawer's save sends cadence_task_id
- [ ] TSK-040 — LinkedIn step, "Log LinkedIn": opens the Log LinkedIn touch dialog with the outcome preselected from the step's category (DM → Sent, follow-up → Follow-up, InMail → In mail) — components/CadenceStepAction.tsx:78, 13 — contactsApi.get
- [ ] TSK-041 — Personal email step, "Log email": opens the Log email dialog — components/CadenceStepAction.tsx:83 — contactsApi.get
- [ ] TSK-042 — Instantly email step, "Add to Instantly campaign": adds the prospect as a lead in the step's campaign, and the button changes to "Added — waiting on send"; the task completes only when the Instantly webhook confirms the send; the server refuses prospects marked booked, not interested or bounced, and stops their sequence — components/CadenceStepAction.tsx:88 — sequencesApi.addTaskToInstantly (POST /api/v1/sequences/tasks/{id}/instantly-add)
- [ ] TSK-043 — Inline red error text when loading the prospect or adding to Instantly fails — components/CadenceStepAction.tsx:94 — —
- [ ] TSK-044 — The Log email dialog has an "Open compose" mailto link to the prospect. There is no in-app send from Tasks — components/LogEmailDialog.tsx:128 — —
- [ ] TSK-045 — The Log email dialog shows the account's Zippy CC alias (zippy+<alias>@…) with a Copy button and a "CC it to attribute" tooltip — components/LogEmailDialog.tsx:135 — companiesApi.get (GET /api/v1/companies/{id})
- [ ] TSK-046 — Logged email outcome: Sent, Replied, No response or Meeting booked, each with a hint line, plus optional notes — components/LogEmailDialog.tsx:151 — —
- [ ] TSK-047 — Saving a logged email: bumps the prospect's manual-email log (status, time, count); updates its sequence status: a booked meeting is never downgraded, Replied sets replied, Sent moves pre-launch prospects to sent; advances the cadence step; writes an email activity (a failure here doesn't block the save) — components/LogEmailDialog.tsx:60 — contactsApi.update (PUT /api/v1/contacts/{id}); activitiesApi.create (POST /api/v1/activities/)
- [ ] TSK-048 — The Log LinkedIn dialog has an "Open LinkedIn profile" link (safe-link checked) — components/LogLinkedInDialog.tsx:119 — —
- [ ] TSK-049 — LinkedIn outcome: Sent, In mail, Accepted, Follow-up, Meeting booked or Meeting rejected, each with a hint line, plus optional notes — components/LogLinkedInDialog.tsx:126 — —
- [ ] TSK-050 — Saving a LinkedIn touch: sets the LinkedIn status and time; updates the sequence status: booked → meeting booked, rejected → not interested, follow-up → replied; advances the cadence step; writes a LinkedIn activity — components/LogLinkedInDialog.tsx:58 — contactsApi.update (PUT /api/v1/contacts/{id}); activitiesApi.create (POST /api/v1/activities/)

### Record Tasks panel (`components/tasks/TaskCenterModal.tsx`)
- [ ] TSK-051 — A per-record Tasks panel. It opens as a modal from prospect rows, the prospect call drawer, account-sourcing company and stakeholder views and the prospect detail page, and renders inline as the deal drawer's Tasks tab — components/tasks/TaskCenterModal.tsx:403; components/deal/DealDetailDrawer.tsx:2382; pages/Contacts.tsx:4870 — —
- [ ] TSK-052 — Header "Track manual follow-ups for <record>", with counters "N manual" (open) and "N history" — components/tasks/TaskCenterModal.tsx:636 — —
- [ ] TSK-053 — "+ Manual task" shows or hides the add form — components/tasks/TaskCenterModal.tsx:792, 818 — —
- [ ] TSK-054 — Add a manual task: Title, at least 3 characters and not only digits or punctuation; Description; Priority: Low, Medium or High (default Medium); Due date and time, sent as an exact moment in time. Save is safe against double clicks — components/tasks/TaskCenterModal.tsx:661, 530 — tasksApi.create (POST /api/v1/tasks/)
- [ ] TSK-055 — Assignee picker in the add form: Unassigned or any user, shown as "Name · ROLE", defaulting to me. Helper text explains the task lands in that person's queue — components/tasks/TaskCenterModal.tsx:673 — getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all)
- [ ] TSK-056 — The "Manual Tasks" section lists open tasks and "History" lists completed and dismissed ones, with a dashed empty state — components/tasks/TaskCenterModal.tsx:715, 747 — tasksApi.listDetailed (GET /api/v1/tasks/?entity_type&entity_id&include_closed&refresh_mode)
- [ ] TSK-057 — Task card: type, priority and status chips, title, description, created date, due date, assignee and created-by — components/tasks/TaskCenterModal.tsx:230 — —
- [ ] TSK-058 — Delete after a confirm; only the task's creator or an admin can (owner/admin) — components/tasks/TaskCenterModal.tsx:258, 609 — tasksApi.remove (DELETE /api/v1/tasks/{id})
- [ ] TSK-059 — Outcome log with templates, then Complete (the outcome is saved as a comment) or Dismiss on open tasks. This includes sequence-step tasks: completing one advances the enrollment and dismissing it ends the enrollment, on the server — components/tasks/TaskCenterModal.tsx:313, 564 — tasksApi.addComment; tasksApi.update (PATCH /api/v1/tasks/{id})
- [ ] TSK-060 — Comments thread with template quick-fill and Add comment — components/tasks/TaskCenterModal.tsx:349, 576 — tasksApi.addComment (POST /api/v1/tasks/{id}/comments)
- [ ] TSK-061 — In modal mode, the X button or a backdrop click closes the panel — components/tasks/TaskCenterModal.tsx:804 — —
- [ ] TSK-062 — Failed actions show a dismissible error banner. Load failures show a panel with Retry; loading shows "Loading tasks…" — components/tasks/TaskCenterModal.tsx:696, 705 — —
- [ ] TSK-063 — The panel renders straight away from a 5-minute per-record cache while it refreshes. After each change it tells the host page, e.g. the deal drawer refetches the deal and its activities — components/tasks/TaskCenterModal.tsx:48, 444 — tasksApi.listDetailed

## Sales analytics and performance

### Page, tabs and navigation (`pages/SalesAnalytics.tsx`)
- [ ] ANA-001 — Open Sales Analytics (Overview tab) at `/sales-analytics`. Every signed-in role can open it; neither the route nor the nav has a role gate — pages/SalesAnalytics.tsx:2392 — —
- [ ] ANA-002 — Switch tabs: Overview, Funnel, Forecast, Pipeline Health, Outreach Analysis, Incentive. Each has its own URL (`/sales-analytics/{funnel|forecast|risk|outreach-analysis|incentive}`); an unknown tab falls back to Overview — pages/SalesAnalytics.tsx:2309; pages/sales-analytics/PerformanceTabs.tsx:2426 — URL /sales-analytics/:tab
- [ ] ANA-003 — Tab links carry the current filter query string, so switching tab or reloading keeps the same window, reps and geography — pages/SalesAnalytics.tsx:2316 — URL ?window&from&to&reps&geo
- [ ] ANA-004 — The performance tabs preload the user list for the admin rep pickers. The heavy Overview payload loads only on the Overview tab — pages/SalesAnalytics.tsx:2408 — performanceApi.listReps (GET /api/v1/performance/reps)

### Global filter bar
- [ ] ANA-005 — Window presets: Today, 1W (default), 1M, 3M, All (3 years). Picking a preset clears any custom range — pages/SalesAnalytics.tsx:2994 — analyticsApi.salesDashboard (GET /api/v1/analytics/sales-dashboard ?window_days)
- [ ] ANA-006 — Custom date range with start and end pickers: applied only once both dates are real and in order; inverted or impossible dates show an inline error; a hover hint shows while one end is missing; ✕ clears it, and it overrides the presets — pages/SalesAnalytics.tsx:3015; pages/sales-analytics/customRange.ts:21 — sales-dashboard ?from_date&to_date
- [ ] ANA-007 — "Mine" quick-view toggle scopes the dashboard to the signed-in user; hidden for superadmins — pages/SalesAnalytics.tsx:3055 — —
- [ ] ANA-008 — Pod buttons (US Pod, ROW Pod) set the rep filter to all pod members in one click; click again to clear. The tooltip lists the members; the rosters are hard-coded in the backend (`core/pods.py`) — pages/SalesAnalytics.tsx:3083 — performanceApi.getPods (GET /api/v1/performance/pods)
- [ ] ANA-009 — Rep filter: a searchable multi-select of active users with a clear-all ✕. Deal metrics filter by the deal's assigned AE; activity metrics filter by the rep the activity is attributed to — pages/SalesAnalytics.tsx:3103, 2135 — getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all); sales-dashboard ?rep_id
- [ ] ANA-010 — Geography filter: a multi-select of America, Rest of the World and unassigned. The server maps raw deal and company regions onto these — pages/SalesAnalytics.tsx:3113 — sales-dashboard ?geography
- [ ] ANA-011 — When a superadmin is viewing, superadmin ("developer") users, themselves included, are left out of the rep filter, leaderboards and rep activity (superadmin) — pages/SalesAnalytics.tsx:244, 2483, 2549 — —
- [ ] ANA-012 — On Overview, a strip shows "As of <time>" and the window the backend actually used (e.g. "Aug 15 – Aug 21"). Other tabs show only the preset or "Custom" — pages/SalesAnalytics.tsx:3128 — —
- [ ] ANA-013 — The Refresh button recomputes Overview now, skipping the 45-second server cache, and makes Pipeline Health, Outreach Analysis and Incentive refetch. It shows a spinner and is disabled while loading — pages/SalesAnalytics.tsx:3144 — sales-dashboard ?force_refresh=true
- [ ] ANA-014 — The filter scope is mirrored into the URL (replacing history, defaults left out), so links can be shared and reloaded. Old bookmarked window values such as 14 still load and show as "14d" — pages/SalesAnalytics.tsx:2554, 2369 — URL ?window ?from ?to ?reps ?geo

### Overview: "Overall Performance" KPI cards
- [ ] ANA-015 — Demo Scheduled card: unique companies whose demo was first scheduled in the window — pages/SalesAnalytics.tsx:2850 — sales-dashboard summary.demo_scheduled_count
- [ ] ANA-016 — Demo Done card: companies first reaching Demo Done in the window — pages/SalesAnalytics.tsx:2859 — sales-dashboard summary.demo_done_count
- [ ] ANA-017 — Qualified card: companies first becoming a qualified lead in the window — pages/SalesAnalytics.tsx:2868 — sales-dashboard summary.qualified_lead_count
- [ ] ANA-018 — POC Agreed card, reported separately from POC WIP — pages/SalesAnalytics.tsx:2877 — sales-dashboard summary.poc_agreed_count
- [ ] ANA-019 — POC WIP card: companies first reaching POC WIP — pages/SalesAnalytics.tsx:2886 — sales-dashboard summary.poc_wip_count
- [ ] ANA-020 — POC Done card (green) — pages/SalesAnalytics.tsx:2895 — sales-dashboard summary.poc_done_count
- [ ] ANA-021 — Commercial Negotiation card (amber) — pages/SalesAnalytics.tsx:2904 — sales-dashboard summary.commercial_negotiation_count
- [ ] ANA-022 — Workshop / MSA card: companies reaching Workshop or MSA Review (amber) — pages/SalesAnalytics.tsx:2913 — sales-dashboard summary.workshop_msa_count
- [ ] ANA-023 — Closed Won card: the number of won deals, with the won value in the tooltip; it turns green above zero — pages/SalesAnalytics.tsx:2922 — sales-dashboard summary.closed_won_count
- [ ] ANA-024 — Won Value card: $ won in the window (abbreviated as K/M), green above zero. It opens the closed-won deals — pages/SalesAnalytics.tsx:2931 — sales-dashboard summary.closed_won_value
- [ ] ANA-025 — Each KPI card has a period-over-period badge comparing against the preceding window of equal length: ▲/▼ %, "New" or "0%" in green, red or grey, with both values in a tooltip — pages/SalesAnalytics.tsx:1219 — sales-dashboard summary.prev_*
- [ ] ANA-026 — Clicking a KPI card that has deals ("View N deals →") opens its milestone deal list. Each row shows: the deal, with event and MQL chips; amount (hidden for demo milestones); AE and SDR; Scheduled On (Demo Scheduled only); Date of Meeting and Meeting Booked With (demo milestones); the header shows the $ total; Esc or the backdrop closes the list — pages/SalesAnalytics.tsx:1288, 348 — sales-dashboard summary.milestone_deals
- [ ] ANA-027 — Export the milestone deal list to CSV; the columns follow the milestone — pages/SalesAnalytics.tsx:426 — client-side CSV
- [ ] ANA-028 — The Demo Scheduled list also shows "Meetings Booked — <scope>" pills (ANA-030 to ANA-034). They are global unique counts, so they add up to the KPI; each opens the bucket drilldown scoped by the page's rep filter — pages/SalesAnalytics.tsx:462, 2806 — analyticsApi.meetingBucketDeals (GET /api/v1/analytics/meeting-bucket-deals ?rep_id)
- [ ] ANA-029 — States: "No data available for this period" when there are no active deals and no activity; a red error panel; a skeleton while loading — pages/SalesAnalytics.tsx:3178, 3163, 3171 — —

### Meetings Booked buckets (Overview list and Rep Activity output)
- [ ] ANA-030 — Next 1 Week: demos first scheduled in the window whose latest meeting date is within 7 days of today — pages/SalesAnalytics.tsx:2084, 2823 — meetingBucketDeals ?bucket=next_1w
- [ ] ANA-031 — Next 1–2 Weeks: the latest meeting date is 7–14 days out — pages/SalesAnalytics.tsx:2092, 2824 — meetingBucketDeals ?bucket=next_2w
- [ ] ANA-032 — >2 Weeks: 14+ days out, or no meeting date — pages/SalesAnalytics.tsx:2100, 2825 — meetingBucketDeals ?bucket=beyond_2w
- [ ] ANA-033 — Direct SQL: the meeting was booked with a VP, SVP or Head/Chief — pages/SalesAnalytics.tsx:2108, 2826 — meetingBucketDeals ?bucket=direct_sql
- [ ] ANA-034 — Demo Rescheduled: demos whose date changed in the window — pages/SalesAnalytics.tsx:2116, 2827 — meetingBucketDeals ?bucket=demo_rescheduled
- [ ] ANA-035 — Bucket drilldown modal: the title names the bucket and the rep/geography scope; columns: deal (with event and MQL chips), AE, SDR, Date of Meeting, Meeting Booked With; a count, Export CSV and an empty state — pages/SalesAnalytics.tsx:679, 2726 — analyticsApi.meetingBucketDeals

### Overview: SDR and AE leaderboards
- [ ] ANA-036 — SDR Leaderboard: one card per SDR, with active deals and open pipeline $; the top row is highlighted — pages/SalesAnalytics.tsx:3201, 1400 — sales-dashboard rep_activity
- [ ] ANA-037 — AE Leaderboard: the same card layout for AEs, using the AE-attributed demo funnel — pages/SalesAnalytics.tsx:3217 — sales-dashboard rep_activity
- [ ] ANA-038 — Each rep card's header shows Touches, Connected and Meetings with period-over-period badges (display only) — pages/SalesAnalytics.tsx:1461 — —
- [ ] ANA-039 — Manual Emails pill, with % of outbound emails — pages/SalesAnalytics.tsx:1468 — —
- [ ] ANA-040 — Instantly Emails pill, with open % and reply % — pages/SalesAnalytics.tsx:1476 — —
- [ ] ANA-041 — Emails In (replies) pill, with % of sent — pages/SalesAnalytics.tsx:1489 — —
- [ ] ANA-042 — Calls pill, with % connected — pages/SalesAnalytics.tsx:1497 — —
- [ ] ANA-043 — LinkedIn reach-outs pill — pages/SalesAnalytics.tsx:1504 — —
- [ ] ANA-044 — Demos Sched / Demos Done / Qualified pills, with Qualified as % of done. The SDR board uses SDR-attributed demos and the AE board AE-attributed demos — pages/SalesAnalytics.tsx:1505, 1519 — —
- [ ] ANA-045 — Click any non-zero pill to open the source-row drilldown for that rep and metric. Zero pills are disabled with "No … in this window" — pages/SalesAnalytics.tsx:1540, 2656 — analyticsApi.salesActivityDrilldown (GET /api/v1/analytics/sales-activity-drilldown)
- [ ] ANA-046 — Only users with the SDR or AE role get a row; activity from anyone else is dropped. Who's included follows the Sales Analytics roster set in Settings (SET-053) — pages/SalesAnalytics.tsx:2956 — roster via settingsApi.getSalesAnalyticsRoster
- [ ] ANA-047 — Export each leaderboard to CSV: rep, role, deals, pipeline, current and previous touches, emails, calls, connected, LinkedIn, meetings, demos. The filename carries the window, reps and geography — pages/SalesAnalytics.tsx:1429, 1379, 2624 — client-side CSV

### Activity drilldown ("Source validation")
- [ ] ANA-048 — Lists the latest source rows behind a number, labelled as a sampled, paginated validation view. Columns: when; type/direction badge and source; person and company; AE and SDR assigned, when present; subject or call outcome; from/to — pages/SalesAnalytics.tsx:952 — analyticsApi.salesActivityDrilldown
- [ ] ANA-049 — "Load more" appends 50 rows at a time — pages/SalesAnalytics.tsx:1196, 2774 — salesActivityDrilldown ?limit=50&offset
- [ ] ANA-050 — On call drilldowns, a "Connected" toggle shows only connected calls. It uses the backend's connected flag, falling back to the connected, callback and answered outcomes — pages/SalesAnalytics.tsx:1024, 985 — —
- [ ] ANA-051 — Expand an email row to read the body inline (▼ Body / ▲ Hide) — pages/SalesAnalytics.tsx:1160 — —
- [ ] ANA-052 — Double-click a row that has a deal to open that deal on the Pipeline page — pages/SalesAnalytics.tsx:1107, 3267 — navigates to /pipeline?deal={id}
- [ ] ANA-053 — Export the rows currently shown (respecting the Connected filter) to CSV — pages/SalesAnalytics.tsx:1046 — client-side CSV
- [ ] ANA-054 — Error, empty ("No source rows found") and skeleton states. Esc or the backdrop closes the drilldown, and a late reply is dropped once another drilldown opens — pages/SalesAnalytics.tsx:1080, 2667 — —

### Overview: Rep Activity focus
- [ ] ANA-055 — The Rep Activity "Input" panel spotlights one rep. "Choose Rep" buttons show touch totals and are sorted by demos scheduled, then by fewest input touches — pages/SalesAnalytics.tsx:1905, 1722 — sales-dashboard rep_weekly_activity
- [ ] ANA-056 — Emails pill: count, reply %, open % — pages/SalesAnalytics.tsx:1862 — —
- [ ] ANA-057 — Calls pill: count, % connected — pages/SalesAnalytics.tsx:1875 — —
- [ ] ANA-058 — LinkedIn pill: count, % accepted, % converted to a meeting — pages/SalesAnalytics.tsx:1887 — —
- [ ] ANA-059 — "N meetings booked" links under Emails, Calls and LinkedIn open a per-channel drilldown (deal, AE, SDR, Meeting Booked With, Meeting Booked From) with Export CSV — pages/SalesAnalytics.tsx:1794, 817, 2750 — analyticsApi.meetingBookedFromDeals (GET /api/v1/analytics/meeting-booked-from-deals)
- [ ] ANA-060 — Pipeline tile ($ open pipeline). Clicking it opens the rep's open deals (deal, stage badge, amount, total, geography label) with Export CSV and a "No active deals" state — pages/SalesAnalytics.tsx:1943, 555, 2704 — analyticsApi.pipelineDeals (GET /api/v1/analytics/pipeline-deals)
- [ ] ANA-061 — Outreach Mix stacked bar chart per week, or per day for windows of 14 days or less: Emails, Calls, LinkedIn, Meetings, with a legend and a tooltip total — pages/SalesAnalytics.tsx:1964 — sales-dashboard activity_bucket_granularity
- [ ] ANA-062 — Call Quality grouped bar chart of Calls vs Connected per bucket. A dashed weekly target line for connected calls appears when a per-rep or role target exists (weekly buckets only) — pages/SalesAnalytics.tsx:2010, 1699 — sales-dashboard quota.weekly_targets
- [ ] ANA-063 — Export the selected rep's bucket-by-bucket activity to CSV — pages/SalesAnalytics.tsx:1836 — client-side CSV
- [ ] ANA-064 — Rep Activity "Output": the five Meetings Booked pills (ANA-030 to ANA-034) for the selected rep — pages/SalesAnalytics.tsx:2070 — meetingBucketDeals ?user_id

### Funnel tab
- [ ] ANA-065 — "Pipeline & Funnel" header with a Week / Month (default) / Quarter period toggle — pages/sales-analytics/PerformanceTabs.tsx:401 — performanceApi.getFunnel (GET /api/v1/performance/funnel)
- [ ] ANA-066 — Rep picker: "Workspace — all reps" or "Name · ROLE" (admin). Non-admins always get their own funnel; the server enforces this — pages/sales-analytics/PerformanceTabs.tsx:405, 248 — getFunnel ?rep_id
- [ ] ANA-067 — The global custom range overrides the period: the toggle greys out with a hint and a "Showing custom range" note appears. The presets and the rep and geography filters don't apply to this tab — pages/sales-analytics/PerformanceTabs.tsx:343, 425 — getFunnel ?period=custom&custom_start&custom_end
- [ ] ANA-068 — Stage conversion table: one row per configured transition (default Reprospect → Demo Scheduled … MSA Review → Closed Won); a highlighted "Overall Pipeline Movement" row; columns: Deals, Median days, Conversion % (≥50% green, ≥25% amber, otherwise red); a definitions footnote — pages/sales-analytics/PerformanceTabs.tsx:435, 468 — getFunnel conversion
- [ ] ANA-069 — Click a conversion row (or press Enter) to list the deals that made that exact move. The Overall row lists every move and adds a Stage Move column — pages/sales-analytics/PerformanceTabs.tsx:477 — performanceApi.getFunnelTransitionDeals (GET /api/v1/performance/funnel-transition-deals)
- [ ] ANA-070 — Spilled Pipeline bar chart: deals that moved into each exit stage this period (Reprospect, Nurture, Backlog, Churned, Not a Fit, Cold, Closed Lost, On Hold, Closed), with count labels and a total-value tooltip — pages/sales-analytics/PerformanceTabs.tsx:528, 784 — getFunnel spilled_pipeline
- [ ] ANA-071 — Click a Spilled Pipeline bar to list those deals and the stage each came from — pages/sales-analytics/PerformanceTabs.tsx:531 — performanceApi.getSpilledPipelineDeals (GET /api/v1/performance/spilled-pipeline-deals)

### Shared deal-list modal (Funnel, Pipeline Health, Forecast)
- [ ] ANA-072 — Deal list modal: columns: Deal, AE Assigned, SDR Assigned, Days in Stage (worked out in the browser), Amount, Current Stage; plus Stage Move or Close Date, depending on where it was opened; the header shows the count and $ total; loading, error and "No deals" states — pages/sales-analytics/PerformanceTabs.tsx:902 — —
- [ ] ANA-073 — Export the deal list modal to CSV — pages/sales-analytics/PerformanceTabs.tsx:964 — client-side CSV

### Pipeline Health tab (route key `risk`)
- [ ] ANA-074 — "Deal Health Red Alerts" panel: deals stuck past fixed time-in-stage thresholds. A tile turns red when its count is above zero — pages/sales-analytics/PerformanceTabs.tsx:1212 — performanceApi.getDealHealth (GET /api/v1/performance/deal-health)
- [ ] ANA-075 — Demo Scheduled > 3 weeks tile — pages/sales-analytics/PerformanceTabs.tsx:1218 — getDealHealth red_alert_buckets
- [ ] ANA-076 — Demo Done > 3 weeks tile — pages/sales-analytics/PerformanceTabs.tsx:1219 — getDealHealth red_alert_buckets
- [ ] ANA-077 — Qualified > 3 weeks tile — pages/sales-analytics/PerformanceTabs.tsx:1220 — getDealHealth red_alert_buckets
- [ ] ANA-078 — PoC Agreed > 4 weeks tile — pages/sales-analytics/PerformanceTabs.tsx:1221 — getDealHealth red_alert_buckets
- [ ] ANA-079 — PoC WIP > 3 weeks tile — pages/sales-analytics/PerformanceTabs.tsx:1222 — getDealHealth red_alert_buckets
- [ ] ANA-080 — PoC Done & Later > 8 weeks tile, covering PoC Done, Commercial Negotiation and MSA Review — pages/sales-analytics/PerformanceTabs.tsx:1223 — getDealHealth red_alert_buckets
- [ ] ANA-081 — Click a red-alert tile (or press Enter) to list its deals, with CSV export — pages/sales-analytics/PerformanceTabs.tsx:1235 — —
- [ ] ANA-082 — Red alerts follow the rep filter only when exactly one rep is selected; they ignore the window and geography. Non-admins always see only their own deals; the server enforces this — pages/sales-analytics/PerformanceTabs.tsx:1133, 92 — getDealHealth ?rep_id
- [ ] ANA-083 — Pipeline by Stage panel with a By Stage / By Rep toggle; it follows the full global scope — pages/sales-analytics/PerformanceTabs.tsx:1297, 1314 — analyticsApi.salesDashboard (pipeline_by_stage, pipeline_by_owner)
- [ ] ANA-084 — By Stage: horizontal bar chart of open pipeline $ per stage, with $ labels and a deal-count tooltip — pages/sales-analytics/PerformanceTabs.tsx:1322, 632 — sales-dashboard pipeline_by_stage
- [ ] ANA-085 — By Rep: one bar per AE, split into stage-coloured segments, with deal count and $ total; unassigned is hidden — pages/sales-analytics/PerformanceTabs.tsx:1327, 668 — sales-dashboard pipeline_by_owner
- [ ] ANA-086 — Click a stage bar or a rep's segment to list the live open deals in that stage, for that rep, within the current geography — pages/sales-analytics/PerformanceTabs.tsx:1324, 1330 — performanceApi.getPipelineStageDeals (GET /api/v1/performance/pipeline-stage-deals)
- [ ] ANA-087 — Overall Sales Pipeline: a "Late Stage · PoC Agreed → Closed" tile counting late-stage deals under $750K, always workspace-wide — pages/sales-analytics/PerformanceTabs.tsx:1368 — performanceApi.getPipelineBuckets (GET /api/v1/performance/pipeline-buckets)
- [ ] ANA-088 — A "Small Avg. Deal Size" tile counting active deals of $100K or less, always workspace-wide — pages/sales-analytics/PerformanceTabs.tsx:1405 — getPipelineBuckets
- [ ] ANA-089 — Click a pipeline-bucket tile to list its deals (Deal Name, Amount, Stage, AE Assigned), with CSV export — pages/sales-analytics/PerformanceTabs.tsx:1352, 1044 — —

### Forecast tab
- [ ] ANA-090 — "Open Deals by Close Date": the live open pipeline whose close date falls in the Week, Month (default), Quarter or Overall period — pages/sales-analytics/PerformanceTabs.tsx:1496, 1526 — performanceApi.getCloseDateBuckets (GET /api/v1/performance/close-date-buckets)
- [ ] ANA-091 — Rep picker (admin). Non-admins see only their own deals; the server enforces this. The tab ignores the global filter bar and Refresh — pages/sales-analytics/PerformanceTabs.tsx:1500 — getCloseDateBuckets ?rep_id
- [ ] ANA-092 — By Stage: horizontal bar chart of $ per stage with a deal-count tooltip — pages/sales-analytics/PerformanceTabs.tsx:1538, 715 — getCloseDateBuckets by_stage
- [ ] ANA-093 — By Rep: one bar per rep, split into stage-coloured segments; unassigned is hidden — pages/sales-analytics/PerformanceTabs.tsx:1543, 828 — getCloseDateBuckets by_rep
- [ ] ANA-094 — Click a bar or segment to list the deals, with a Close Date column and CSV export — pages/sales-analytics/PerformanceTabs.tsx:1540, 1560 — performanceApi.getCloseDateDeals (GET /api/v1/performance/close-date-deals)

### Outreach Analysis tab
- [ ] ANA-095 — "Account Analysis" spotlight: choose a row from "Choose Account" (ranked by total touches, then pipeline $) to see its name and a prospect-count badge — pages/sales-analytics/PerformanceTabs.tsx:2031, 1940, 1890 — analyticsApi.salesDashboard (rep_weekly_activity)
- [ ] ANA-096 — Call Touchpoints pill: total calls, a mobile-number count badge, first attempts, 2nd+ attempts, meetings booked — pages/sales-analytics/PerformanceTabs.tsx:1902 — —
- [ ] ANA-097 — Email Touchpoints pill: total, first attempts, minimum 3 attempts — pages/sales-analytics/PerformanceTabs.tsx:1914 — —
- [ ] ANA-098 — LinkedIn pill: total, connection requested, intro message sent, follow-up message sent — pages/sales-analytics/PerformanceTabs.tsx:1924 — —
- [ ] ANA-099 — Weekly or daily Outreach Mix stacked bar chart (Emails, Calls, LinkedIn, Meetings) with a legend — pages/sales-analytics/PerformanceTabs.tsx:1977 — —
- [ ] ANA-100 — This tab follows the full global scope: window, custom range, reps, geography and Refresh — pages/sales-analytics/PerformanceTabs.tsx:2011 — sales-dashboard

### Incentive tab
- [ ] ANA-101 — "SDR Incentive — SQL Target" board with a Week / Month (default) / Quarter toggle and period-label and total-SQL pills. The base target is flat per period (backend default 2 / 7 / 21) and isn't prorated — pages/sales-analytics/PerformanceTabs.tsx:2252 — performanceApi.getIncentives (GET /api/v1/performance/incentives)
- [ ] ANA-102 — One row per SDR: Direct SQL: demo done with a VP, SVP or Head/Chief meeting; Qualified: moved into Qualified with a Director or AVP meeting; Total (de-duplicated) and a progress bar; "Target hit" or "N to go"; Attainment % (≥100% green, ≥70% amber, otherwise red) — pages/sales-analytics/PerformanceTabs.tsx:2285, 2293 — getIncentives
- [ ] ANA-103 — The roster is the SDRs on the pod rosters, narrowed by the global rep filter (e.g. the pod buttons). A custom range's end date picks which period is shown; window presets are ignored — pages/sales-analytics/PerformanceTabs.tsx:2176 — getIncentives ?rep_id&anchor
- [ ] ANA-104 — Click a Direct SQL or Qualified count to list its deals (Deal, AE, SDR, Date of Meeting or Date Qualified, Meeting Booked With, Source, Current Stage), with CSV export — pages/sales-analytics/PerformanceTabs.tsx:2309, 2317, 2056 — performanceApi.getIncentiveDeals (GET /api/v1/performance/incentives/deals)
- [ ] ANA-105 — Edit an SDR's target for the selected period inline: Enter or Save confirms, Esc cancels (admin) — pages/sales-analytics/PerformanceTabs.tsx:2368 — performanceApi.setIncentiveTarget (PUT /api/v1/performance/incentives/targets/{sdrId})
- [ ] ANA-106 — Reset an overridden SDR target back to the workspace base target. The link shows only on overridden targets (admin) — pages/sales-analytics/PerformanceTabs.tsx:2379 — setIncentiveTarget {target: null}
- [ ] ANA-107 — Empty state "No SDRs found yet", error banners for load and save failures, and sideways scrolling on narrow screens — pages/sales-analytics/PerformanceTabs.tsx:2274 — —

### Event chips (shared, `components/EventChips.tsx`)
- [ ] ANA-108 — Event-tag chips on deal rows: the first 2 show, the rest collapse to "+N" with the full list on hover. Analytics modals use a dark "ink" variant — components/EventChips.tsx:6 — —
- [ ] ANA-109 — An MQL chip marks marketing-lead deals next to the event chips — components/EventChips.tsx:78 — —
- [ ] ANA-110 — Chips can be removable (× per tag) and can highlight tags selected in a filter; the account and prospect pages use this — components/EventChips.tsx:27, 51 — —

## Data room

### Data room page (`/data-room`, `pages/DataRoom.tsx`, `pages/data-room/*`)
- [ ] DRM-001 — Six tabs, each with a one-line description: Sales Lifecycle, Knowledge Pool, Decks, Videos, Demo Recordings, Post Poc Collaterals — pages/DataRoom.tsx:26 — —
- [ ] DRM-002 — The Sales Lifecycle tab embeds a static SOP document in an iframe, with "Open in new tab". It checks the file first and explains "document is not deployed" if it gets a 404 or the app page back — pages/DataRoom.tsx:193, 58 — GET /data-room/index.html (static, no-store)
- [ ] DRM-003 — The static Sales Lifecycle SOP page is a 13-stage flowchart. It runs from sourcing and outreach through the SDR → AE handoff, discovery, POC, infosec/legal and commercials to close. It has yes/no decision points, collapsible branches, tags and about 65 links to Google Docs, Drive and Metabase, plus a "Supporting Library" appendix; one placeholder link only shows an alert — frontend/public/data-room/index.html — static file baked into the frontend image
- [ ] DRM-004 — Clicking a category tab loads that category's items; every click refetches. The tab shows "· N files" — pages/DataRoom.tsx:119, 103 — dataRoomApi.list (GET /api/v1/data-room/items?category=)
- [ ] DRM-005 — Add File modal: Title, required; Embed URL, required; the hint suggests a Google Docs, Slides or Drive share link or a direct PDF, and the server requires http/https; an optional Thumbnail URL. Cancel or Add file; errors show inline, and the grid reloads after saving — pages/data-room/AddItemForm.tsx:59; pages/DataRoom.tsx:247 — dataRoomApi.create (POST /api/v1/data-room/items)
- [ ] DRM-006 — Item cards show a category icon and label (Google Docs, Google Slides / PDF, Demo video, Call recording or Post-POC collateral) and the title. Click, Enter or Space opens the preview — pages/data-room/ItemsGrid.tsx:107 — —
- [ ] DRM-007 — Preview modal: shows the title and raw URL and embeds http(s) links in an iframe; other links get "This link can't be previewed". It has "Open in new tab" and closes with its button or a backdrop click — pages/data-room/PreviewModal.tsx:14 — —
- [ ] DRM-008 — Delete an item from a trash icon that appears on hover, after a confirm ("cannot be undone"). A spinner shows meanwhile, an error banner on failure, and the item's preview closes if it is open — pages/data-room/ItemsGrid.tsx:167; pages/DataRoom.tsx:136 — dataRoomApi.remove (DELETE /api/v1/data-room/items/{id})
- [ ] DRM-009 — Grid states: "Loading files…", "Couldn't load files" with Retry, and the empty state "No files yet — add one from Google Drive" — pages/data-room/ItemsGrid.tsx:50 — —
- [ ] DRM-010 — No role gating: any signed-in user can view, add and delete items. The server records who created each item and lists items oldest first — pages/DataRoom.tsx:157; app/api/v1/endpoints/data_room.py:9 — GET/POST/DELETE /api/v1/data-room/items

## Team management

### Team page (`/team`, `pages/TeamManagement.tsx`)
- [ ] TEAM-001 — Open Team from the desktop sidebar footer. The link shows only to admins and to roles with Manage team; the mobile More menu has no Team entry — components/layout/Sidebar.tsx:188 — getCachedRolePermissions (GET /api/v1/settings/role-permissions)
- [ ] TEAM-002 — Who can manage: admins always; AE, SDR and Marketing only when their role has the Manage team flag. The header line explains what the viewer can do — pages/TeamManagement.tsx:62 — getCachedRolePermissions (GET /api/v1/settings/role-permissions)
- [ ] TEAM-003 — Member list: managers see every user, deactivated ones included; others see active users only, from the cache — pages/TeamManagement.tsx:91 — authApi.listUsers (GET /api/v1/auth/users); getCachedUsers → authApi.listAllUsers (GET /api/v1/auth/users/all)
- [ ] TEAM-004 — Counts: Total Members, Super Admins, Admins, AEs, SDRs, Marketing (no Agency card) — pages/TeamManagement.tsx:257 — —
- [ ] TEAM-005 — Each row shows an avatar or initial, the name with "(you)", email, a role badge (Super Admin, Admin, AE, SDR, Marketing, Agency), Active or Deactivated, and the joined date. A skeleton shows while loading — pages/TeamManagement.tsx:304 — —
- [ ] TEAM-006 — Add a member before their first Google sign-in. Name and email are required, and the email is lowercased. The role can be SDR, AE, Marketing or Agency; admins can also choose Admin (perm:manage_team) — pages/TeamManagement.tsx:193 — authApi.createUser (POST /api/v1/auth/users)
- [ ] TEAM-007 — Change a teammate's role inline from a dropdown; the Admin option shows only to admins (perm:manage_team) — pages/TeamManagement.tsx:369 — authApi.updateUser (PATCH /api/v1/auth/users/{id} {role})
- [ ] TEAM-008 — Deactivate or reactivate a teammate (perm:manage_team) — pages/TeamManagement.tsx:383 — authApi.updateUser (PATCH /api/v1/auth/users/{id} {is_active})
- [ ] TEAM-009 — Delete a teammate permanently after a confirm (admin) — pages/TeamManagement.tsx:395 — authApi.deleteUser (DELETE /api/v1/auth/users/{id})
- [ ] TEAM-010 — Locked rows: your own row reads "Your account". Superadmin rows (unless you are a superadmin) and admin rows (for non-admins) read "Admin-managed" — pages/TeamManagement.tsx:363 — —
- [ ] TEAM-011 — Server rules show up as alerts: the last active admin can't be demoted, deactivated or deleted; you can't change your own role or delete yourself; superadmin is reserved; a user referenced by records can't be deleted ("Deactivate instead") — pages/TeamManagement.tsx:104; app/api/v1/endpoints/auth.py:431, 490 — PATCH/DELETE /api/v1/auth/users/{id}
- [ ] TEAM-012 — A spinner shows on the row being updated. The shared users cache is cleared after every add, change or delete — pages/TeamManagement.tsx:101 — —
- [ ] TEAM-013 — On mobile the stats use 2 columns, the add form 1 column, and the table becomes stacked cards (mobile) — pages/TeamManagement.tsx:171 — —
- [ ] TEAM-014 — A footer note says added members sign in with Google using the same email — pages/TeamManagement.tsx:421 — —

## Settings

### Settings page shell (`/settings`, `pages/Settings.tsx`)
- [ ] SET-001 — Open Settings from the desktop sidebar footer or the mobile More menu. It has a left tab list (sticky on desktop) and opens on Email Sync — pages/Settings.tsx:1698 — —
- [ ] SET-002 — 13 tabs. Everyone sees Email Sync, Outreach AI, Pipeline, Permissions, Pre-Meeting, Reports, Sync Schedule, Notifications and Zippy. Admins also see System Prompt, System Health, Trash and Danger zone. The selected tab lives only in memory, so a reload returns to Email Sync — pages/Settings.tsx:1700 — —
- [ ] SET-003 — All settings load in one batch when the page opens: shared inbox, report sender, the four report configs, outreach content and timing, deal and prospect lanes, ClickUp, role permissions, pre-meeting, sync schedule and personal Gmail status — pages/Settings.tsx:300 — getCachedGmailSync (GET /api/v1/settings/email-sync); settingsApi.getReportSender, getSalesReportSettings, getIndiaSalesReportSettings, getWeeklyDigestSettings, getTeamActivityReportSettings, getOutreachContent, getOutreach, getDealStages, getProspectStages, getClickUpCrmSettings, getPreMeetingAutomation, getSyncSchedule (GET /api/v1/settings/{report-sender, sales-report, sales-report/india, weekly-digest, team-activity-report, outreach-content, outreach, deal-stages, prospect-stages, clickup-crm, pre-meeting-automation, sync-schedule}); getCachedRolePermissions (GET /api/v1/settings/role-permissions); personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status)
- [ ] SET-004 — Every action shows an inline banner (green on success, amber on error) plus a toast titled "Done" or "Something needs attention" — pages/Settings.tsx:416 — —
- [ ] SET-005 — Coming back from Google OAuth, the page reads `?gmail=connected|error`, `?gmail_connected=1&email=` and `?report_sender=connected|error`. It shows the result, reloads settings, strips the params from the URL, and after a personal connect starts watching the sync — pages/Settings.tsx:426 — URL ?gmail ?gmail_connected ?report_sender ?email
- [ ] SET-006 — Responsive layout: at ≤1080 px the tab list becomes a grid above the content, and at ≤768 px the report forms drop to one column (mobile) — index.css:2174 — —

### Email Sync tab
- [ ] SET-007 — An explainer for shared-inbox tracking shows the CC alias pattern reps should use (`inbox+deal-name@domain`), built from the saved inbox — pages/Settings.tsx:1749 — —
- [ ] SET-008 — A shared-inbox status chip: Loading, Connected, Needs connect, Sync needs attention or Not set up. Any Gmail `last_error` shows as an amber banner on this tab — pages/Settings.tsx:1755 — —
- [ ] SET-009 — Toggle "Zippy-only email tracking": only emails CC'd to the `zippy+deal` alias are tracked, and the contact-match fallback and per-rep bulk inbox sync pause (admin) — pages/Settings.tsx:1773 — settingsApi.updateSyncSchedule (PATCH /api/v1/settings/sync-schedule {zippy_only_email_sync})
- [ ] SET-010 — Edit the shared mailbox address and Save inbox. Non-admins see it read-only, with a note (admin) — pages/Settings.tsx:1810 — settingsApi.updateGmailInbox (PATCH /api/v1/settings/email-sync)
- [ ] SET-011 — Connect Gmail for the shared inbox through Google OAuth. A changed inbox is saved first, then the browser redirects. Not allowed while viewing as someone else (admin) — pages/Settings.tsx:1814 — settingsApi.getGmailConnectUrl (GET /api/v1/settings/email-sync/google/connect-url)
- [ ] SET-012 — Disconnect the shared-inbox Gmail; sync pauses until an admin reconnects it (admin) — pages/Settings.tsx:1818 — settingsApi.disconnectGmail (DELETE /api/v1/settings/email-sync/google)
- [ ] SET-013 — "Sync now" queues an immediate shared-inbox sync; it's disabled until Gmail is connected (admin) — pages/Settings.tsx:1822 — settingsApi.triggerEmailSync (POST /api/v1/email-sync/trigger)
- [ ] SET-014 — A connection status card shows the connected mailbox, when it was connected, the last sync time and the polling interval in minutes — pages/Settings.tsx:1835 — getCachedGmailSync (GET /api/v1/settings/email-sync)
- [ ] SET-015 — Report sender: set the Gmail mailbox that sends scheduled reports, then Save sender (admin) — pages/Settings.tsx:1907 — settingsApi.updateReportSender (PATCH /api/v1/settings/report-sender)
- [ ] SET-016 — "Connect Gmail send" grants send permission to the report sender through OAuth; a changed sender is saved first (admin) — pages/Settings.tsx:1911 — settingsApi.getReportSenderConnectUrl (GET /api/v1/settings/report-sender/google/connect-url)
- [ ] SET-017 — "Disconnect sender" pauses scheduled report emails until it is reconnected (admin) — pages/Settings.tsx:1915 — settingsApi.disconnectReportSender (DELETE /api/v1/settings/report-sender/google); settingsApi.getReportSender (GET /api/v1/settings/report-sender)
- [ ] SET-018 — Report sender status chip (Ready to send, Needs Gmail connect, Not set up), the last error, and a details card with the configured sender, connected Gmail, send permission (Granted or Missing) and connected-at time — pages/Settings.tsx:1879 — —
- [ ] SET-019 — A three-step "How it works" explainer for shared-inbox tracking — pages/Settings.tsx:1951 — —
- [ ] SET-020 — "Connect my Gmail" / "Reconnect Gmail" connects my personal Gmail and Google Calendar through OAuth (any user) — pages/Settings.tsx:1994 — personalEmailSyncApi.getConnectUrl (GET /api/v1/personal-email-sync/connect)
- [ ] SET-021 — "Sync now" for my personal inbox and calendar. Status is then polled every 10 s until the scan finishes or fails, and the result is announced — pages/Settings.tsx:2003 — personalEmailSyncApi.trigger (POST /api/v1/personal-email-sync/trigger); personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status)
- [ ] SET-022 — Personal sync cards: status (Not connected, Syncing…, Email connected but calendar permission missing, Connected), the connected email, last synced time, and whether the historical backfill is complete — pages/Settings.tsx:2015 — —
- [ ] SET-023 — A guidance banner that follows the sync state: sign-in expired or revoked, calendar permission missing, first scan running, catching up, or all connected (checks every 10 min). It includes an inline "reconnect once to refresh permissions" link — pages/Settings.tsx:2058 — personalEmailSyncApi.getConnectUrl (GET /api/v1/personal-email-sync/connect)
- [ ] SET-024 — Capability cards for personal sync: email-to-deal mapping, prospect matching, AI task generation, 90-day historical backfill — pages/Settings.tsx:2095 — —
- [ ] SET-025 — The Knowledge Source panel (Drive folder plus Zippy index) sits at the bottom of Email Sync (internals: ZIP-065 to ZIP-080) — pages/Settings.tsx:2111 — (see ZIP)
- [ ] SET-026 — The personal and workspace Drive folders load only once personal Gmail is connected (same as ZIP-072) — pages/Settings.tsx:369 — driveApi.getCurrentFolder (GET /api/v1/drive/folder/current); driveApi.getAdminFolder (GET /api/v1/drive/folder/admin)
- [ ] SET-027 — Pick my personal Drive folder, whose files only I see, in the Drive folder picker; toast "Drive folder saved" (same as ZIP-070) — pages/Settings.tsx:380 — driveApi.selectFolder (POST /api/v1/drive/folder/select)
- [ ] SET-028 — Pick the workspace-wide Drive folder that every user sees; toast "Workspace folder saved". The picker's title and description change for this mode (same as ZIP-070) (admin) — pages/Settings.tsx:4053 — driveApi.selectAdminFolder (POST /api/v1/drive/folder/select-admin)
- [ ] SET-029 — Clear my personal Drive folder (same as ZIP-071) — pages/Settings.tsx:402 — driveApi.clearFolder (POST /api/v1/drive/folder/clear)

### Outreach AI tab
- [ ] SET-030 — Read-only chips show the current sequence timing ("Step N: Email/Call/LinkedIn · Day D") — pages/Settings.tsx:2141 — settingsApi.getOutreach (GET /api/v1/settings/outreach)
- [ ] SET-031 — Edit the shared General AI prompt for outreach generation: tone, CTA style, banned phrasing, guardrails. Neither the UI nor the server limits who can edit it — pages/Settings.tsx:2159 — settingsApi.getOutreachContent (GET /api/v1/settings/outreach-content)
- [ ] SET-032 — Edit the LinkedIn prompt that guides connection notes — pages/Settings.tsx:2176 — —
- [ ] SET-033 — Add a step template, up to 20 — pages/Settings.tsx:2195 — —
- [ ] SET-034 — A warning shows when there are more templates than timing steps; the extra templates stay unused until the timing grows — pages/Settings.tsx:2201 — —
- [ ] SET-035 — For each template, set the channel (Email, Call, LinkedIn), label, goal, subject hint, prompt hint and reference body (which supports `{{first_name}}` and `{{company_name}}`). A matching timing chip shows — pages/Settings.tsx:2211 — —
- [ ] SET-036 — Remove a template; at least one must stay, and the remaining steps are renumbered — pages/Settings.tsx:2224 — —
- [ ] SET-037 — Save outreach settings: fields are trimmed and steps renumbered. The result applies only to new outreach generation — pages/Settings.tsx:2323 — settingsApi.updateOutreachContent (PATCH /api/v1/settings/outreach-content)

### Pipeline tab (deal and prospect lanes, ClickUp source)
- [ ] SET-038 — View the shared deal lanes in order: number, colour, name, read-only stage id and Active/Closed group. Non-admins see them read-only, with a note — pages/Settings.tsx:3850 — settingsApi.getDealStages (GET /api/v1/settings/deal-stages)
- [ ] SET-039 — Add a deal lane; it starts as "New Stage N", grey, Active (admin) — pages/Settings.tsx:3842 — —
- [ ] SET-040 — Change a lane's colour with a colour picker, rename it, and set its group to Active or Closed (admin) — pages/Settings.tsx:3853 — —
- [ ] SET-041 — Reorder lanes with Move up and Move down buttons (admin) — pages/Settings.tsx:3883 — —
- [ ] SET-042 — Delete a lane; at least one must remain. On save, the server refuses to remove lanes that still hold deals and reports the count per stage (admin) — pages/Settings.tsx:3885 — —
- [ ] SET-043 — Save pipeline lanes: blank names become "Stage N"; existing ids never change; new lanes take an id from their final label, with `_2`-style suffixes for duplicates (admin) — pages/Settings.tsx:3896 — settingsApi.updateDealStages (PATCH /api/v1/settings/deal-stages)
- [ ] SET-044 — Prospect lanes editor for the Pipeline prospect tab: view, add, recolour, rename, regroup, reorder and delete lanes, keeping at least one (admin) — pages/Settings.tsx:3929 — settingsApi.getProspectStages (GET /api/v1/settings/prospect-stages)
- [ ] SET-045 — Save prospect lanes. New lanes keep their placeholder id, and nothing stops removing a lane that still holds prospects (admin) — pages/Settings.tsx:3975 — settingsApi.updateProspectStages (PATCH /api/v1/settings/prospect-stages)
- [ ] SET-046 — Set the ClickUp Sales CRM source IDs (Team, Space, Deals List) that the ClickUp import uses; a blank field falls back to the environment default (admin) — pages/Settings.tsx:4002 — settingsApi.getClickUpCrmSettings (GET /api/v1/settings/clickup-crm)
- [ ] SET-047 — Save the ClickUp source (admin) — pages/Settings.tsx:4037 — settingsApi.updateClickUpCrmSettings (PATCH /api/v1/settings/clickup-crm)

### Permissions tab
- [ ] SET-048 — View the role permission matrix: five flags (Import from CRM, Migrate prospects, Manage team roles, Run pre-meeting intel, Manage call reports) for AE, SDR, Marketing and Agency, each Allowed or Blocked. Non-admins see it read-only — pages/Settings.tsx:2347; lib/cachedFetch.ts:75 — getCachedRolePermissions → settingsApi.getRolePermissions (GET /api/v1/settings/role-permissions)
- [ ] SET-049 — Toggle any flag for any role (admin) — pages/Settings.tsx:2386 — —
- [ ] SET-050 — Save role permissions; this also clears the cached permissions (admin) — pages/Settings.tsx:2403 — settingsApi.updateRolePermissions (PATCH /api/v1/settings/role-permissions)
- [ ] SET-051 — Prospect visibility: a toggle per non-admin teammate between "Sees all prospects" and "Own + unassigned". It saves immediately and reverts if the save fails. The server currently ignores this list (SET-007-D) (admin) — pages/Settings.tsx:2425 — authApi.listUsers (GET /api/v1/auth/users); settingsApi.getProspectVisibility (GET /api/v1/settings/prospect-visibility); settingsApi.updateProspectVisibility (PUT /api/v1/settings/prospect-visibility)
- [ ] SET-052 — A "Workspace-wide access enabled" notice about pipeline visibility. It is informational only, with no toggle (admin) — pages/Settings.tsx:2451 — —
- [ ] SET-053 — Sales Analytics roster: add teammates to the Sales Analytics activity rows and drilldowns. AEs and SDRs are always included and locked on. It saves immediately and reverts if the save fails (admin) — pages/Settings.tsx:2474 — settingsApi.getSalesAnalyticsRoster (GET /api/v1/settings/sales-analytics-roster); settingsApi.updateSalesAnalyticsRoster (PATCH /api/v1/settings/sales-analytics-roster)

### Pre-Meeting tab
- [ ] SET-054 — An explainer for pre-meeting automation and its delivery flow: an email with the prep-page link goes to the deal owner plus the linked AE/SDR. Non-admins see it read-only — pages/Settings.tsx:3436 — settingsApi.getPreMeetingAutomation (GET /api/v1/settings/pre-meeting-automation)
- [ ] SET-055 — Turn automatic pre-meeting sends on or off (admin) — pages/Settings.tsx:3456 — —
- [ ] SET-056 — Set the send window in hours before the meeting (1–168, default 12) (admin) — pages/Settings.tsx:3470 — —
- [ ] SET-057 — Set the prep generation window in hours (1–168, default 48); on save it is raised to at least the send window (admin) — pages/Settings.tsx:3486 — —
- [ ] SET-058 — Choose the send mode, "Hours before each meeting" or "Daily at a fixed time"; the helper text changes with it (admin) — pages/Settings.tsx:3504 — —
- [ ] SET-059 — In daily mode, pick the send time and a timezone from a curated list of IANA zones. A saved zone that isn't on the list stays selectable (admin) — pages/Settings.tsx:3543 — —
- [ ] SET-060 — Toggle "Generate missing research automatically", which runs account research and demo strategy before sending (admin) — pages/Settings.tsx:3569 — —
- [ ] SET-061 — "Run now" processes due meetings immediately, ignoring the daily window, and reports how many were checked, generated, emailed and skipped (admin) — pages/Settings.tsx:3586 — settingsApi.runPreMeetingAutomationNow (POST /api/v1/settings/pre-meeting-automation/run-now)
- [ ] SET-062 — Save pre-meeting settings; hour values are clamped to range (admin) — pages/Settings.tsx:3590 — settingsApi.updatePreMeetingAutomation (PATCH /api/v1/settings/pre-meeting-automation)

### Reports tab
- [ ] SET-063 — Summary cards: the US schedule (On/Off, time and timezone), the India schedule (On/Off, number of send days) and my report access (Can manage or View only) — pages/Settings.tsx:2516 — —
- [ ] SET-064 — Historical US pod report: pick the period (Month to date, Prior 3 full months, Custom range) and an as-of date or start and end dates. Changing any of these clears the preview (perm:manage_reports) — pages/Settings.tsx:2541 — —
- [ ] SET-065 — Preview report: shows the subject, the period, the number of reps and a Rep / Calls / Connected / Meetings table (perm:manage_reports) — pages/Settings.tsx:2574 — settingsApi.previewUsPodCallReport (GET /api/v1/sales-reports/us-pod-call-report?report_type&date|period_start&period_end)
- [ ] SET-066 — Email the report to one recipient. It defaults to my email and must contain "@"; a custom period needs both dates; staging only delivers to the allowlist (perm:manage_reports) — pages/Settings.tsx:2578 — settingsApi.sendUsPodCallReport (POST /api/v1/sales-reports/us-pod-call-report/send?recipient=…)
- [ ] SET-067 — US pod report: turn scheduled call reports on or off. Manual preview and send still work while it's off (perm:manage_reports) — pages/Settings.tsx:2610 — settingsApi.getSalesReportSettings (GET /api/v1/settings/sales-report)
- [ ] SET-068 — US pod report: set the send timezone (free-text IANA), send hour and send minute (perm:manage_reports) — pages/Settings.tsx:2621 — —
- [ ] SET-069 — US pod report: set the business-day cutoff timezone and cutoff hour, and the timezone used for the date in the report title (perm:manage_reports) — pages/Settings.tsx:2639 — —
- [ ] SET-070 — US pod report: tick send days Mon–Sun (Mon–Sat by default) (perm:manage_reports) — pages/Settings.tsx:2654 — —
- [ ] SET-071 — US pod report: pick the weekly report day, when the weekly report replaces the daily one, and "Skip weekend report periods" (perm:manage_reports) — pages/Settings.tsx:2663 — —
- [ ] SET-072 — Production recipients box, separated by commas, semicolons, spaces or new lines. It is parsed and de-duplicated on save; invalid entries are flagged inline and block the save (perm:manage_reports) — pages/Settings.tsx:2676 — —
- [ ] SET-073 — Staging safety: a switch to allow scheduled sends outside production, plus a recipient allowlist for non-production (perm:manage_reports) — pages/Settings.tsx:2681 — —
- [ ] SET-074 — Shows the last scheduled send time and its send key — pages/Settings.tsx:2695 — —
- [ ] SET-075 — "Send test report" sends a daily report now to the configured recipients (the allowlist in staging), not just to me (perm:manage_reports) — pages/Settings.tsx:2703 — settingsApi.sendSalesReportTest (POST /api/v1/sales-reports/us-pod-call-report/send)
- [ ] SET-076 — Save report settings (perm:manage_reports) — pages/Settings.tsx:2707 — settingsApi.updateSalesReportSettings (PATCH /api/v1/settings/sales-report)
- [ ] SET-077 — Pipeline stage-change alerts: a recipient list emailed instantly on every deal stage move; an empty list turns alerts off. It loads when the Reports tab opens and flags invalid emails inline (admin) — pages/Settings.tsx:2726 — performanceApi.getSettings (GET /api/v1/performance/settings)
- [ ] SET-078 — Save alert recipients (admin) — pages/Settings.tsx:2741 — performanceApi.updateSettings (PUT /api/v1/performance/settings {stage_change_alert_emails})
- [ ] SET-079 — India pod report: turn scheduled reports on or off, tick send days, then Save India schedule (perm:manage_reports) — pages/Settings.tsx:2758 — settingsApi.getIndiaSalesReportSettings (GET /api/v1/settings/sales-report/india); settingsApi.updateIndiaSalesReportSettings (PATCH /api/v1/settings/sales-report/india)
- [ ] SET-080 — Weekly CRM digest, a Monday summary of stage changes, DND / Not a Fit accounts and new imports: turn it on or off, set the send timezone, hour and minute, and tick send days (Mon by default) (admin) — pages/Settings.tsx:2798 — settingsApi.getWeeklyDigestSettings (GET /api/v1/settings/weekly-digest)
- [ ] SET-081 — Weekly digest: production recipients, staging safety (non-production switch plus allowlist) and the last scheduled send (admin) — pages/Settings.tsx:2841 — —
- [ ] SET-082 — "Send test digest" sends now to the configured recipients and reports whether delivery was full, partial or failed (admin) — pages/Settings.tsx:2868 — settingsApi.sendWeeklyDigestTest (POST /api/v1/sales-reports/weekly-digest/send)
- [ ] SET-083 — Save digest settings (admin) — pages/Settings.tsx:2872 — settingsApi.updateWeeklyDigestSettings (PATCH /api/v1/settings/weekly-digest)
- [ ] SET-084 — Team activity report, with Monday Calls, Email and LinkedIn numbers per AE and SDR plus a team total: turn it on or off, set the send timezone, hour and minute (9:30 by default), and tick send days (admin) — pages/Settings.tsx:2891 — settingsApi.getTeamActivityReportSettings (GET /api/v1/settings/team-activity-report)
- [ ] SET-085 — Team activity report: production recipients, staging safety (non-production switch plus allowlist) and the last scheduled send (admin) — pages/Settings.tsx:2934 — —
- [ ] SET-086 — "Send test report" sends only to my own email and doesn't touch the guard against duplicate weekly sends (admin) — pages/Settings.tsx:2961 — settingsApi.sendTeamActivityReportTest (POST /api/v1/settings/team-activity-report/send-test)
- [ ] SET-087 — Save team activity report settings (admin) — pages/Settings.tsx:2965 — settingsApi.updateTeamActivityReportSettings (PATCH /api/v1/settings/team-activity-report)

### Sync Schedule tab
- [ ] SET-088 — Turn tl;dv meeting sync on or off, and see the last synced time or "No sync run yet". Non-admins see it read-only (admin) — pages/Settings.tsx:2996 — settingsApi.getSyncSchedule (GET /api/v1/settings/sync-schedule)
- [ ] SET-089 — Set the tl;dv sync interval in minutes (1–60, default 5), the page size (5–50, default 10) and the maximum pages per run (1–10, default 2) (admin) — pages/Settings.tsx:3017 — —
- [ ] SET-090 — Set the email sync interval in seconds (60–3600, default 180) and the hour in UTC (0–23, default 2) when deal health is recalculated (admin) — pages/Settings.tsx:3069 — —
- [ ] SET-091 — "Sync tl;dv now" queues a background run (admin) — pages/Settings.tsx:3100 — settingsApi.triggerTldvSync (POST /api/v1/settings/sync-schedule/tldv-now)
- [ ] SET-092 — "Stop tl;dv sync": the current run stops between meetings, and future scheduled runs are turned off (admin) — pages/Settings.tsx:3104 — settingsApi.stopTldvSync (POST /api/v1/settings/sync-schedule/tldv-stop)
- [ ] SET-093 — Save the sync schedule (admin) — pages/Settings.tsx:3109 — settingsApi.updateSyncSchedule (PATCH /api/v1/settings/sync-schedule)

### Notifications tab
- [ ] SET-094 — An explainer: clicking Call on desktop pushes a notification to your phone that opens the dialer with the number filled in (SHL-059 to SHL-062) — pages/Settings.tsx:3249 — —
- [ ] SET-095 — On desktop the tab points you to enable this on your phone instead of showing a toggle — pages/Settings.tsx:3259 — —
- [ ] SET-096 — Enable or Disable call notifications on this device. This registers or removes a web-push subscription and triggers the browser's permission prompt (SHL-056, SHL-058) (mobile) — pages/Settings.tsx:3294 — enablePush / disablePush (lib/push.ts → pushApi.getVapidPublicKey GET /api/v1/push/vapid-public-key; pushApi.subscribe POST /api/v1/push/subscribe; pushApi.unsubscribe DELETE /api/v1/push/subscribe)
- [ ] SET-097 — Explains why notifications can't be turned on (unsupported browser, server missing VAPID keys, permission denied, iOS install needed), with chips for Browser support, Server configured and Permission (mobile) — pages/Settings.tsx:3280 — getSubscriptionState (lib/push.ts → GET /api/v1/push/vapid-public-key; GET /api/v1/push/subscriptions)
- [ ] SET-098 — Send a test to my registered devices. Toasts cover not configured, no devices, sent to N devices, expired subscription removed, and failed (mobile) — pages/Settings.tsx:3308 — pushApi.sendTest (POST /api/v1/push/test)
- [ ] SET-099 — An iOS tip to add Beacon to the Home Screen. The subscription state is re-checked each time the tab opens (mobile) — pages/Settings.tsx:3334 — —

### Zippy tab
- [ ] SET-100 — Zippy assistant overview, with a Connected or Setup needed chip based on personal Gmail — pages/Settings.tsx:3135 — —
- [ ] SET-101 — Drive Access: "Connect my Gmail" grants the Drive permissions Zippy needs to search my files and upload generated documents — pages/Settings.tsx:3168 — personalEmailSyncApi.getConnectUrl (GET /api/v1/personal-email-sync/connect)
- [ ] SET-102 — Disconnect my personal Gmail; activity already synced stays in the CRM — pages/Settings.tsx:3158 — personalEmailSyncApi.disconnect (POST /api/v1/personal-email-sync/disconnect)
- [ ] SET-103 — "Sync now" from the Zippy tab — pages/Settings.tsx:3162 — personalEmailSyncApi.trigger (POST /api/v1/personal-email-sync/trigger)
- [ ] SET-104 — Cards show the connected email, last synced time, and whether the Calendar, Drive and Send permissions are Granted or Missing — pages/Settings.tsx:3176 — personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status)
- [ ] SET-105 — A "Reply from CRM is disabled" warning appears when the Gmail send permission is missing — pages/Settings.tsx:3221 — —
- [ ] SET-106 — When Gmail isn't connected, a hint links straight to the Email Sync tab — pages/Settings.tsx:3229 — —
- [ ] SET-107 — The Knowledge Source panel appears again here. Everyone can set a personal folder; the workspace folder is admin-only (internals: ZIP-065 to ZIP-080) — pages/Settings.tsx:3235 — (see ZIP)

### System Prompt tab (`zippy-prompt`)
- [ ] SET-108 — View Zippy's global system prompt with its status (built-in default or custom override) and character count; it loads when the tab opens (admin) — pages/Settings.tsx:3357 — settingsApi.getZippySystemPrompt (GET /api/v1/settings/zippy-system-prompt)
- [ ] SET-109 — Edit the prompt in a monospace editor and save. Saving an empty prompt reverts to the default; changes take effect from the next user turn (ZIP-060) (admin) — pages/Settings.tsx:3389 — settingsApi.updateZippySystemPrompt (PATCH /api/v1/settings/zippy-system-prompt)
- [ ] SET-110 — "Reset to default", after a confirm; it's disabled when the default is already in use (admin) — pages/Settings.tsx:3398 — settingsApi.updateZippySystemPrompt (PATCH /api/v1/settings/zippy-system-prompt {prompt:""})
- [ ] SET-111 — Reload the prompt from the server (admin) — pages/Settings.tsx:3408 — settingsApi.getZippySystemPrompt (GET /api/v1/settings/zippy-system-prompt)

### System Health tab
- [ ] SET-112 — Scheduled-job health table, loaded when the tab opens. Each job shows (admin): job and task name, and schedule; last run, and last time it actually did work; a status badge: Failing, Stale, Idle, OK or No data; the last error or skip reason; run, failure and skip counts — pages/Settings.tsx:3766 — settingsApi.getJobHealth (GET /api/v1/admin/job-health)
- [ ] SET-113 — Refresh job health, with loading, empty and error states (admin) — pages/Settings.tsx:3754 — settingsApi.getJobHealth (GET /api/v1/admin/job-health)

### Trash tab
- [ ] SET-114 — View soft-deleted accounts: name, domain, "merged into X", prospect count and deleted date (the latest 50, no paging) (admin) — pages/Settings.tsx:3630 — trashApi.listCompanies (GET /api/v1/companies/trash?limit=50)
- [ ] SET-115 — Restore an account. The confirm explains what comes back (its prospects and the deals deleted with it), or that a merged account comes back empty. The deal list reloads if deals were restored, with a toast (admin) — pages/Settings.tsx:3662 — trashApi.restoreCompany (POST /api/v1/companies/{id}/restore)
- [ ] SET-116 — View soft-deleted deals: name, account, stage id, value and deleted date (the latest 50) (admin) — pages/Settings.tsx:3682 — trashApi.listDeals (GET /api/v1/deals/trash?limit=50)
- [ ] SET-117 — Restore a deal after a confirm. Its activity, stage history and stakeholders come back; dismissed tasks stay dismissed. A toast confirms (admin) — pages/Settings.tsx:3712 — trashApi.restoreDeal (POST /api/v1/deals/{id}/restore)
- [ ] SET-118 — Refresh Trash, with loading, empty ("Trash is empty") and error states and a footnote on the restore rules (admin) — pages/Settings.tsx:3617 — trashApi.listCompanies (GET /api/v1/companies/trash); trashApi.listDeals (GET /api/v1/deals/trash)

### Danger zone tab (`components/DangerZonePanel.tsx`)
- [ ] SET-119 — The Danger zone tab holds permanent, team-wide data wipes that skip Trash (admin) — pages/Settings.tsx:3739 — —
- [ ] SET-120 — Clear Account Sourcing permanently deletes every account from Account Sourcing imports, with its prospects, deals, activities, meetings, signals, demos and batches. Manually added accounts stay. Requires typing the confirm phrase (admin) — components/DangerZonePanel.tsx:18 — accountSourcingApi.resetData (POST /api/v1/account-sourcing/reset/account-sourcing)
- [ ] SET-121 — Clear Workspace permanently deletes all accounts, prospects, deals, meetings, tasks, activities, signals, demos, battlecards and batches. Users and settings stay. Requires its own confirm phrase (admin) — components/DangerZonePanel.tsx:25 — accountSourcingApi.resetData (POST /api/v1/account-sourcing/reset/workspace)
- [ ] SET-122 — The wipe button enables only on an exact phrase match, and Enter submits. Each wipe shows its own result counts or error inline (admin) — components/DangerZonePanel.tsx:95 — —

## Dormant / hidden

These features exist in code (and usually on the backend) but are switched off, unreachable, or have no UI caller. Each needs a deliberate keep or drop decision for the rewrite.

### Shell and global
- [ ] SHL-001-D — Global search still returns "Knowledge" results (sales resources) linking to `/knowledge-base?resource=`. The Knowledge Base page was removed (commit a3c9f3d) and no route matches, so the link opens a blank page — app/api/v1/endpoints/global_search.py:394; App.tsx:112 — globalSearchApi.search (GET /api/v1/search/global)
- [ ] SHL-002-D — Knowledge base / sales resources management: list, upload, create, edit, delete, filter options. The page is gone; the client functions and backend remain — lib/api/workspace.ts:881-937; app/api/v1/endpoints/sales_resources.py:57-276 — resourcesApi.list/get/create/upload/update/delete/options (GET/POST/PUT/DELETE /api/v1/resources…, POST /api/v1/resources/upload, GET /api/v1/resources/meta/options)
- [ ] SHL-003-D — Sales Workspace home: summary counts, alerts, insights and per-stage readiness. The page was removed (a3c9f3d); the client functions and backend remain — lib/api/workspace.ts:1464-1470; app/api/v1/endpoints/workspace.py:515-861 — workspaceApi.summary (GET /api/v1/workspace/summary); workspaceApi.alerts (GET /api/v1/workspace/alerts); workspaceApi.insights (GET /api/v1/workspace/insights); workspaceApi.stageStatus (GET /api/v1/workspace/stages/{stage})
- [ ] SHL-004-D — Execution tracker: tracked items with progress, a summary, a per-record update log, and posting an update. The page was removed (a3c9f3d); the client functions and backend remain — lib/api/workspace.ts:1114-1153; app/api/v1/endpoints/execution_tracker.py:40-115 — executionTrackerApi.listItems (GET /api/v1/execution-tracker/items); executionTrackerApi.summary (GET /api/v1/execution-tracker/summary); executionTrackerApi.getUpdates (GET /api/v1/execution-tracker/items/{entityType}/{entityId}/updates); executionTrackerApi.createUpdate (POST /api/v1/execution-tracker/updates)
- [ ] SHL-005-D — Custom demo assistance: generate demos from a file, editor or brief, check status, revise, delete, view HTML. The page was removed (a3c9f3d); the client functions and backend remain. It belongs to prospecting and is listed here so it isn't lost — lib/api/prospecting.ts:300-363 — customDemoApi.* (GET /api/v1/custom-demos/, POST /api/v1/custom-demos/generate-from-file|generate-from-editor|generate-from-brief, GET /api/v1/custom-demos/{id}/status, POST /api/v1/custom-demos/{id}/revise, DELETE /api/v1/custom-demos/{id}, GET /api/v1/custom-demos/{id}/html)
- [ ] SHL-006-D — Read-only rich-text renderer component (RichTextDisplay); nothing imports it — components/RichTextDisplay.tsx:9 — —

### Aircall softphone
- [ ] CAL-001-D — `window.__aircallOpen()` (open the panel without dialling) is defined, but nothing calls it — components/AircallPhone.tsx:240 — —
- [ ] CAL-002-D — Server-side Aircall helpers with no UI caller: workspace config (numbers and agents); user lookup by email; availabilities; a server-initiated call (a fallback to the SDK); webhook registration — lib/api/integrations.ts:31-49; app/api/v1/endpoints/aircall.py:28-143 — aircallApi.getConfig (GET /api/v1/aircall/config); aircallApi.getUserByEmail (GET /api/v1/aircall/user-by-email); aircallApi.getAvailabilities (GET /api/v1/aircall/availabilities); aircallApi.initiateCall (POST /api/v1/aircall/call); aircallApi.registerWebhook (POST /api/v1/aircall/register-webhook)

### Zippy
- [ ] ZIP-001-D — Delete conversation. The handler is written (it removes the row from the list straight away), but no button calls it: the `confirmDeleteId` state is never set and the `danger` button style is never used — components/zippy/ZippyPanel.tsx:444, 105, 900 — zippyApi.delete (DELETE /api/v1/zippy/conversations/{id})
- [ ] ZIP-002-D — Archive conversation: the client function and endpoint exist, but nothing in the UI calls them. The list endpoint already hides archived chats — lib/api/integrations.ts:348; app/api/v1/endpoints/zippy.py:408 — zippyApi.archive (POST /api/v1/zippy/conversations/{id}/archive)
- [ ] ZIP-003-D — Source citations: each reply returns citations (file name, Drive link, snippet, score), but the message bubble never shows them — lib/api/integrations.ts:276 — —
- [ ] ZIP-004-D — Limiting retrieval to chosen sources: the client and backend support a `source_ids` field on send, but the UI never sets it — lib/api/integrations.ts:323; app/services/zippy_agent.py:1142 — zippyApi.send {source_ids}
- [ ] ZIP-005-D — Gmail-connected indicator in the panel: the status is fetched each time the panel opens, but `emailConnected` is never displayed — components/zippy/ZippyPanel.tsx:110, 161 — personalEmailSyncApi.getStatus (GET /api/v1/personal-email-sync/status)
- [ ] ZIP-006-D — Conversation summary: list and detail responses include `summary`, but the UI never shows it — lib/api/integrations.ts:284 — —

### Pipeline
- [ ] PIP-001-D — Stage forecast strip: count, value and stage-to-stage conversion % per stage, with a show/hide toggle. It is still computed but hasn't been rendered since commit ca44b1f — pages/Pipeline.tsx:2281, 1795 — —
- [ ] PIP-002-D — Desktop Prospects board. The rail lost its Prospects entry in a0eab59, so the desktop prospect lanes and their filters (search, stage, AE/SDR assignee, company geography) only appear if Prospects was picked on the mobile toggle and the window then widens past 768 px — pages/Pipeline.tsx:3173, 2232, 3438 — contactsApi.board
- [ ] PIP-003-D — Drag a prospect between lanes, which writes outreach_lane, sequence_status and instantly_status. It exists only on that unreachable desktop prospect board — pages/Pipeline.tsx:2912, 511 — contactsApi.update (PUT /api/v1/contacts/{id})
- [ ] PIP-004-D — A "Convert this prospect to a deal?" prompt (Not now / Convert) after dropping a prospect into Meeting Booked. It is reachable only through the prospect drag above — pages/Pipeline.tsx:2924, 3822 — dealsApi.create; dealsApi.addContact
- [ ] PIP-005-D — A trash icon on prospect cards to delete a prospect (with a confirm), plus +Email/+Phone/+LinkedIn quick chips. Desktop prospect card only (admin) — pages/Pipeline.tsx:1221, 1240, 2710 — contactsApi.delete (DELETE /api/v1/contacts/{id})
- [ ] PIP-006-D — Prospect CSV export, for the whole visible list or per lane. Columns: title, persona, email, phone, AE, SDR, sequence and Instantly status, tracking label, score and summary. Desktop prospect board only — pages/Pipeline.tsx:2491, 2516 — —
- [ ] PIP-007-D — Prospect summary-tile settings (which lanes count as Active, ToFU …). The gear edits them only on the desktop prospect tab; the mapping is still used for the mobile "M active" count — pages/Pipeline.tsx:2450, 2997 — settingsApi.updatePipelineSummarySettings (admin)
- [ ] PIP-008-D — An "Add Prospect" modal (first and last name, email, phone, title, required company, LinkedIn). Nothing opens it — pages/Pipeline.tsx:1643, 1863, 3867 — contactsApi.create (POST /api/v1/contacts/)
- [ ] PIP-009-D — Prospect CSV migration upload with a results alert (perm:prospect_migration). The handler and permission check exist, but no file input or button is rendered (removed in a0eab59) — pages/Pipeline.tsx:3069, 2386, 1865 — contactsApi.importCsv (POST /api/v1/contacts/import-csv)
- [ ] PIP-010-D — "Delete ALL prospects", with a confirm. The handler isn't wired to any control — pages/Pipeline.tsx:2721 — contactsApi.bulkDelete (DELETE /api/v1/contacts/bulk)
- [ ] PIP-011-D — Replace-mode ClickUp import, which wipes deals, activities, tasks and companies first. The client always sends replace_existing:false, though the "Cleared" result box is kept. The API's limit and skip-comments/skip-subtasks options are unused — pages/Pipeline.tsx:1037, 3020; lib/api/crm.ts:504 — crmImportsApi.importClickUpSalesCrm

### Deals
- [ ] DEA-001-D — MEDDPICC "Auto-fill with Beacon AI" button. `SHOW_MEDDPICC_AUTO_FILL = false` hides it; the handler and endpoint still exist — components/deal/MeddpiccPanel.tsx:13, 158-183; components/deal/DealDetailDrawer.tsx:2367-2376 — dealsApi.autoFillMeddpicc (POST /api/v1/deals/{id}/meddpicc/auto-fill)
- [ ] DEA-002-D — A "Beacon suggests" strip on Overview: up to 3 open AI next-action tasks with "Let Beacon do it" / "Mark reviewed" and Dismiss. Turned off by `SYSTEM_TASKS_ENABLED = false`, and system tasks are also off on the backend — components/deal/DealDetailDrawer.tsx:507-605, 1588-1594 — tasksApi.list (GET /api/v1/tasks/?entity_type=deal); tasksApi.accept (POST /api/v1/tasks/{id}/accept); tasksApi.update (PATCH /api/v1/tasks/{id})
- [ ] DEA-003-D — Link and unlink deal contacts from the drawer: search with 2+ characters, pick a role, link all of the account's contacts, unlink. The state and handlers exist but nothing renders them, and the unlink API is called nowhere in the app — components/deal/DealDetailDrawer.tsx:679-683, 1063-1112 — dealsApi.addContact (POST /api/v1/deals/{id}/contacts); dealsApi.removeContact (DELETE /api/v1/deals/{id}/contacts/{contactId}); contactsApi.list
- [ ] DEA-004-D — Every drawer open loads all of the account's contacts, but they are never shown (left over from DEA-003-D) — components/deal/DealDetailDrawer.tsx:713, 733-735 — contactsApi.listAllForCompany (GET /api/v1/contacts/?company_id={id})
- [ ] DEA-005-D — A "Convert to Deal" button in the drawer header for in-progress prospects. Unreachable, because no caller passes `onConvert` (Pipeline's prospect drawer has its own) — components/deal/DealDetailDrawer.tsx:1487-1496 — —
- [ ] DEA-006-D — A standalone draggable DealCard (health dot, company, name, value, days in stage, and an "Open" on hover that goes to `/pipeline?deal=`). Nothing imports it; Pipeline defines its own card — components/deal/DealCard.tsx:21-66 — —

### Meetings
- [ ] MTG-001-D — List-card actions that are wired but not rendered: Run intel, mark an overdue meeting Completed or Cancelled, and one-click Unlink. The slimmed card ignores these handlers, so nothing in the UI can set a meeting's status — pages/PreMeetingAssistance.tsx:810, 825, 843, 255 — meetingsApi.runIntelligence; meetingsApi.update (PUT /api/v1/meetings/{id} {status} or {company_id:null, deal_id:null, manually_linked:true})
- [ ] MTG-002-D — The full prep content on list cards is gone, but its helpers remain unused (stakeholder cards, recent activity per channel, title/company mismatch). The page still fetches activities for every deal and never shows them — pages/PreMeetingAssistance.tsx:103, 705 — activitiesApi.list (GET /api/v1/activities/?deal_id=)
- [ ] MTG-003-D — The tl;dv recording link is imported on the meetings table but never rendered, so there's no per-row recording link — pages/Meetings.tsx:6 — meetingsApi.getRecordingUrl (GET /api/v1/meetings/{id}/recording-url)
- [ ] MTG-004-D — AI pre-meeting brief generation has a client function and an endpoint, but no button. pre_brief only counts toward "Brief ready" — lib/api/crm.ts:753 — meetingsApi.generatePreBrief (POST /api/v1/meetings/{id}/pre-brief)
- [ ] MTG-005-D — Post-meeting scoring from raw notes has no UI. It would produce a score, what went right and wrong, next steps and a MOM draft. Only meeting_score appears, in the table. The stored post-meeting and link fields are never shown: raw_notes, ai_summary, mom_draft, what_went_*, next_steps, meeting_url, recording_url — lib/api/crm.ts:767 — meetingsApi.postScore (POST /api/v1/meetings/{id}/post-score)
- [ ] MTG-006-D — Battlecard management has a client but no screen: list, search, get, create, update, delete and seed defaults. The Battlecards page was removed in a3c9f3d; battlecards now appear only read-only inside intel results — lib/api/crm.ts:790 — battlecardsApi.* (GET/POST/PUT/DELETE /api/v1/battlecards/…, POST /api/v1/battlecards/seed)
- [ ] MTG-007-D — A simple meeting list by company, deal or status is never called — lib/api/crm.ts:677 — meetingsApi.list (GET /api/v1/meetings/)
- [ ] MTG-008-D — The account intelligence brief is imported on meeting detail but never called there; only CompanyDetail uses it — pages/MeetingDetail.tsx:17 — intelligenceApi.getAccountBrief (GET /api/v1/intelligence/{companyId})
- [ ] MTG-009-D — Two admin-only backend jobs have no UI and no client function: re-run the auto-linker over unlinked meetings (a dry run by default), and backfill L1/L2/L3 call levels — app/api/v1/endpoints/meetings.py:428, 454 — POST /api/v1/meetings/relink-unlinked; POST /api/v1/meetings/backfill-call-levels

### Tasks
- [ ] TSK-001-D — System (Beacon-recommended) task handling. Guidance text exists for 28 action codes, including the AI codes t_stage, t_amount, t_close, t_medpicc, t_contact and t_critical. Its actions: "Let Beacon do it" / "Mark reviewed" (accept); "I'll do it myself", which copies the task to a manual one for me and dismisses the original; Dismiss. It is unreachable: the Tasks page asks for task_type=manual, the panel filters to manual, the backend has ENABLE_SYSTEM_TASKS=False, and /accept rejects non-system tasks — pages/Tasks.tsx:483; components/tasks/TaskCenterModal.tsx:276; components/tasks/systemTaskGuidance.ts:12 — tasksApi.accept (POST /api/v1/tasks/{id}/accept); tasksApi.create; tasksApi.update
- [ ] TSK-002-D — Priority-matrix metadata: a P0/P1/P2 label in place of the priority chip, plus an owner hint, SLA label and escalation hint. It never shows, because only system-task payloads set it — pages/Tasks.tsx:54, 477; components/tasks/TaskCenterModal.tsx:68 — —
- [ ] TSK-003-D — A meeting follow-up block on a task: meeting summary, action items, and the follow-up email draft with "Copy draft". It never shows, because only system meeting-recap tasks (from tl;dv) carry that payload — pages/Tasks.tsx:119; components/tasks/TaskCenterModal.tsx:95 — —
- [ ] TSK-004-D — AI task refresh on read: the panel polls once more after 1.8 s when the server answers X-Beacon-Refresh-Mode "queued". It has no effect, because the backend forces refresh_mode=none while system tasks are off — components/tasks/TaskCenterModal.tsx:458 — tasksApi.listDetailed refresh_mode=auto
- [ ] TSK-005-D — Editing a task's title, description, priority, assignee or role after it is created, and reopening a closed task. The PATCH endpoint accepts these, but the UI only ever changes status and due_at — lib/api/workspace.ts:103 — tasksApi.update (PATCH /api/v1/tasks/{id})
- [ ] TSK-006-D — Assigning a task to a role (assigned_role admin/ae/sdr) when creating it. The API accepts it, but no UI sends it — lib/api/workspace.ts:89 — tasksApi.create (POST /api/v1/tasks/)
- [ ] TSK-007-D — Listing, editing and deleting reminders. remindersApi.list, update and delete exist but are never called; reminders are only created, from Prospecting and the call drawer (prospects inventory) — lib/api/integrations.ts:53 — GET /api/v1/reminders/; PATCH /api/v1/reminders/{id}; DELETE /api/v1/reminders/{id}
- [ ] TSK-008-D — An admin cleanup that dismisses open tasks on closed or inactive deals. The backend route exists, with no client function or UI (admin) — app/api/v1/endpoints/tasks.py:697 — POST /api/v1/tasks/admin/dismiss-inactive-deal-tasks

### Sales analytics
- [ ] ANA-001-D — Rankings tab. The component exists but isn't in the tab list, so it can't be reached. It has: a metric dropdown: most calls connected, demos done, POCs procured, deals won, highest win rate, fastest cycle time; a Week/Month/Quarter toggle; medals for the top 3 and relative bars — pages/sales-analytics/PerformanceTabs.tsx:1585 — performanceApi.getLeaderboard (GET /api/v1/performance/leaderboards)
- [ ] ANA-002-D — Scorecard tab: per-rep metrics against weekly and monthly targets, with red/amber/green colouring. The UI was removed (comment at :2421) and the client function has no caller, but the backend endpoint is still live — lib/api/workspace.ts:182 — performanceApi.getScorecard (GET /api/v1/performance/scorecard)
- [ ] ANA-003-D — The Targets tab was removed. No UI anywhere edits weekly/monthly activity targets, red/amber/green bands, stuck-deal thresholds, stage probabilities, conversion transitions, the workspace timezone or the reply lookback. Settings uses the same endpoint only for stage-change alert emails — pages/sales-analytics/PerformanceTabs.tsx:2421; pages/Settings.tsx:1462 — performanceApi.updateSettings (PUT /api/v1/performance/settings)
- [ ] ANA-004-D — Monthly unique funnel (demo done → POC agreed/WIP/done → closed won, per month). The client function is never called, and the same `monthly_unique_funnel` field in the dashboard payload is never rendered — lib/api/workspace.ts:810 — analyticsApi.monthlyFunnelSummary (GET /api/v1/analytics/monthly-funnel-summary)
- [ ] ANA-005-D — Fields fetched in the sales-dashboard payload but never shown: `highlights`, with stalled, overdue and missing-close-date drilldown hints; `velocity_by_stage`; forecast by month, week and bucket (Overview still sends forecast_granularity=month); weighted amounts, plus summary pipeline, forecast and average deal size; overdue, missing-close-date and stale counts; monthly and team targets — lib/api/workspace.ts:672; pages/SalesAnalytics.tsx:2594 — analyticsApi.salesDashboard
- [ ] ANA-006-D — The Forecast tab's Commit / Best Case (forecast category) panel was removed, though a comment still mentions it. A deal's forecast_category isn't reported anywhere in analytics — pages/sales-analytics/PerformanceTabs.tsx:1436 — —
- [ ] ANA-007-D — Funnel "movement within the period" tiles: the MovementTile component is defined but never used, though the panel subtitle still promises movement — pages/sales-analytics/PerformanceTabs.tsx:560, 402 — —
- [ ] ANA-008-D — The deal-health payload's configurable stuck-deal list (total_stuck, by_stage, and deals against stuck_thresholds_days) isn't rendered. The UI shows only the hard-coded red-alert buckets — pages/sales-analytics/PerformanceTabs.tsx:1212 — performanceApi.getDealHealth
- [ ] ANA-009-D — Drilldowns for all Emails, Connected calls, Live calls, Meetings and Touches have labels in the handler, but nothing opens them. The leaderboard Touches, Connected and Meetings stats are display-only — pages/SalesAnalytics.tsx:2656, 1461 — analyticsApi.salesActivityDrilldown
- [ ] ANA-010-D — The "Live calls" series is in the chart data and the focus CSV but is never plotted — pages/SalesAnalytics.tsx:1770, 1842 — —
- [ ] ANA-011-D — Outreach Analysis "call quality trends": the subtitle promises them and `ACCOUNT_CALL_KEYS` (Calls vs Connected) is defined, but no call-quality chart is drawn — pages/sales-analytics/PerformanceTabs.tsx:1728, 2032 — —
- [ ] ANA-012-D — The milestone deals modal works out a "Reached On" / "Closed On" date but never shows that column — pages/SalesAnalytics.tsx:374 — —
- [ ] ANA-013-D — The meeting-bucket modal variant without a "Meeting Booked With" column can't be reached, because `showMeetingBookedWith = true` is hard-coded — pages/SalesAnalytics.tsx:698 — —

### Data room
- [ ] DRM-001-D — Item thumbnail and creator: Add File stores an optional thumbnail URL and the server records created_by, but cards show neither — pages/data-room/AddItemForm.tsx:150; pages/data-room/ItemsGrid.tsx:111 — dataRoomApi.create thumbnail_url

### Team management
- [ ] TEAM-001-D — Bulk-create teammates so imports (ClickUp, CSV) can match them. The client function exists, but nothing in the UI calls it (perm:manage_team) — lib/api/workspace.ts:985 — authApi.seedUsers (POST /api/v1/auth/users/seed)

### Settings
- [ ] SET-001-D — Editing outreach step timing (per-step delays). The client function exists, but Settings shows the timing read-only and nothing calls it — lib/api/workspace.ts:1202 — settingsApi.updateOutreach (PATCH /api/v1/settings/outreach)
- [ ] SET-002-D — Deal funnel stage grouping (TOFU/MOFU/BOFU), checked against the configured lanes. Backend only: no client function and no UI (admin) — app/api/v1/endpoints/settings.py:794 — GET/PATCH /api/v1/settings/deal-funnel
- [ ] SET-003-D — A per-user "see all deals" allowlist. Backend only, and the server no longer reads it, since the pipeline is visible to everyone (admin) — app/api/v1/endpoints/settings.py:1213 — GET/PUT /api/v1/settings/deal-visibility
- [ ] SET-004-D — Connecting the shared Zippy calendar through OAuth, which feeds the daily AE meeting-reminder job. There is no UI; the endpoint refuses callers who are viewing as someone else (admin) — app/api/v1/endpoints/settings.py:1333 — GET /api/v1/settings/zippy-calendar/google/connect-url
- [ ] SET-005-D — India pod call report preview and on-demand send. Backend only; the UI only schedules the India report (perm:manage_reports) — app/api/v1/endpoints/sales_reports.py:76 — GET /api/v1/sales-reports/india-pod-call-report; POST /api/v1/sales-reports/india-pod-call-report/send
- [ ] SET-006-D — Weekly digest preview. Backend only; the UI can only send (admin) — app/api/v1/endpoints/sales_reports.py:130 — GET /api/v1/sales-reports/weekly-digest
- [ ] SET-007-D — The prospect visibility allowlist (SET-051) saves but has no effect: `can_view_all_prospects` always returns true, so everyone sees all prospects and only edits stay owner-only — pages/Settings.tsx:2415 — PUT /api/v1/settings/prospect-visibility

## Cross-cutting

These behaviours span many screens. They have no IDs, but the rewrite has to reproduce each one (or consciously change it).

### Feedback: toasts, confirms and error display
- **Toasts.** Global toasts sit top-right in four tones: success, info, warning, error. Success and info last 5 s; warning and error last 6.5 s. Each toast has its own timer and a dismiss button (lib/ToastContext.tsx:56, 91).
- **`window.alert` override.** The toast provider overrides `window.alert` app-wide: any `alert()` shows as an info toast titled "Notice", not a blocking dialog (lib/ToastContext.tsx:73). Places that call `alert()` therefore actually toast: Team errors, unsupported voice input, the dormant migration result.
- **How each area reports results:**
  - Settings shows an inline banner and a toast for every action (pages/Settings.tsx:416).
  - Pipeline uses toasts: "Move failed", "Moved without notes", "Bulk update failed", "Conversion failed", "Prospect not linked".
  - The Tasks page toasts failures only, never successes (pages/Tasks.tsx:860).
  - TaskCenterModal, Meetings, Sales Analytics, the Zippy panel and the knowledge panel show errors inline.
- **Confirms:**
  - Native `window.confirm`: deal delete (after an inline confirm), task delete, data room item delete, meeting delete, knowledge Reset, Zippy prompt reset, Trash restores, user delete.
  - Danger Zone requires typing a confirm phrase.
  - The rich-text link button uses `window.prompt`.
  - Deal document delete has no confirm.
- **API errors:**
  - FastAPI `detail` strings, and 422 validation arrays, become readable messages (lib/api/core.ts:95).
  - Structured error bodies (e.g. a duplicate deal) ride along on the thrown error, so callers can branch on them (lib/api/core.ts:164).
- **401 handling.** A 401 never hard-redirects; it triggers the session re-check and banner (SHL-015).
- **Error boundaries and reporting.** App-level and page-level boundaries (SHL-063, SHL-064). Render errors only go to the console; Sentry forwarding is a TODO (components/ErrorBoundary.tsx:50).
- **No 404 route.** Unknown URLs render a blank page (App.tsx:112-161). Known dead links:
  - global search "Knowledge" results (SHL-001-D);
  - the Zippy expired-document page's "Back to Zippy" link to `/zippy`.
- **Silent failures to fix or keep deliberately:**
  - Pipeline: prospect drawer save and summary-settings save show no error (pages/Pipeline.tsx:1510, 2997).
  - Meetings table: load has no catch (pages/Meetings.tsx:375).
  - Meeting detail: delete, link, unlink and save-attendees have no catch (pages/MeetingDetail.tsx:726, 747, 794, 905).
- **Stale-response guards.** Request sequence counters drop late replies in:
  - the meeting lists (pages/PreMeetingAssistance.tsx:596; pages/Meetings.tsx:373);
  - Tasks (pages/Tasks.tsx:622);
  - analytics drilldowns (pages/SalesAnalytics.tsx:2651);
  - the opportunities modal (components/deal/AccountOpportunitiesModal.tsx:28).
  - The Zippy panel also guards replies to their own thread (ZIP-024).

### Realtime, polling and background jobs
- **Server-Sent Events.** The only realtime channel is the deal board stream (PIP-005, PIP-006). It is read through `fetch` so the Bearer token can be sent. The server heartbeat is 25 s and the client coalesces updates over 500 ms (hooks/useBoardStream.ts).
- **Polling intervals:**
  - notification unread count: 45 s (skips hidden tabs; refreshes on focus);
  - open-task badge: 60 s (same);
  - personal Gmail sync status: 10 s while a sync is being watched;
  - ClickUp import status: 5 s;
  - knowledge index status: 5 s, for up to about 60 min;
  - call recording transcription: 3 s.
- **Analytics.** No polling. The server keeps a 45 s snapshot cache with request coalescing; Refresh forces a recompute (app/api/v1/endpoints/analytics.py:77).
- **Background jobs surfaced in the UI:**
  - ClickUp import (PIP-081);
  - knowledge indexing (ZIP-077);
  - tl;dv sync (SET-091, SET-092);
  - shared and personal email sync (SET-013, SET-021);
  - pre-meeting automation "Run now" (SET-061);
  - job health table (SET-112);
  - nightly deal-health recalculation (hour set in SET-090);
  - Zippy document purge (ZIP-059);
  - reminders that become notifications and pushes (SHL-054, SHL-055).

### Caching
- **Cached global data.** Users, role permissions and Gmail sync settings use a 60 s cache with in-flight de-duplication. It is cleared explicitly after edits: saving permissions, changing the inbox, and Team changes (lib/cachedFetch.ts).
- **Other caches:**
  - stage labels: 5 min (lib/stageLabels.ts:11);
  - the shared event list: a module cache feeding every dropdown (lib/useEventOptions.ts:8);
  - TaskCenterModal: a per-record cache for 5 min (components/tasks/TaskCenterModal.tsx:48).
- **Data room.** Category lists are refetched on every tab click.
- **Lazy loading.** These load only on first use: every page, the deal drawer, the MEDDPICC panel, the Drive pickers, the rich-text editor, the global search modal, the Aircall SDK and the pipeline table view.

### Time zones and dates
- **UTC parsing.** The API layer appends "Z" to timestamps that lack a time zone, so naive server times are read as UTC (lib/api/core.ts:55).
- **Display formats.** Everything shows in the browser's local time:
  - `formatDate` gives en-US "Mon D, YYYY, h:mm AM" (lib/utils.ts:97);
  - `formatDateOnly` gives "Mon D, YYYY" (lib/utils.ts:115);
  - the performance tabs use en-GB dates instead (pages/sales-analytics/PerformanceTabs.tsx:872), which is inconsistent;
  - relative times appear in notifications, Zippy and meetings.
- **Date-only fields.** close_date, close_date_est and date-only task dues are handled as local calendar dates (lib/utils.ts:127), which avoids a one-day shift west of UTC.
  - A date-only task due means 23:59 local.
  - Legacy dues stored at exactly 00:00 UTC are read as dates (components/tasks/taskDue.ts).
  - TaskCenterModal shows due times with `formatDate`, so a legacy date-only due can appear as the previous evening in US time zones.
- **Date-time inputs.** `datetime-local` values are converted to UTC on save: meeting time, next-step due, call follow-up, task due in the panel.
- **Zippy.** The browser time zone goes with every message (ZIP-023).
- **Reports and automation:**
  - send, cutoff and title time zones are free-text IANA names (SET-068, SET-069);
  - pre-meeting uses a curated IANA list (SET-059);
  - the deal-health hour is in UTC (SET-090).
- **Analytics bucketing.** Day and week buckets use the workspace time zone from performance settings (default UTC). Windows of 14 days or less use daily buckets (app/api/v1/endpoints/analytics.py:274, 351).
- **CSV files.** Export filenames use the UTC date (pages/Pipeline.tsx:2517).

### Currency
- **Per-deal currency.** Each deal has its own currency (20 supported, lib/currencies.ts). Pipeline columns, totals and weighted values stay per currency and are never converted (PIP-044, PIP-013). Cards and the drawer format amounts in the deal's own currency (DEA-031, DEA-032).
- **New Deal is USD only.** The modal always creates USD deals; currency can be changed afterwards in the drawer (PIP-078).
- **Analytics treats everything as USD.** It shows every amount as $K/$M, and the backend sums raw deal values with no conversion, so non-USD deals are added as if they were USD (pages/SalesAnalytics.tsx:248; pages/sales-analytics/PerformanceTabs.tsx:598).
- **Other places that ignore the deal's currency:**
  - Trash shows a deal's value as "$" (pages/Settings.tsx:3708);
  - meeting detail ARR is always USD (pages/MeetingDetail.tsx:1781).

### Persistence (what survives a reload)
- **URL state:**
  - pipeline filters: `?view ?deal ?stage ?assignee ?stalled ?overdue ?missing_close_date ?needs_attention ?close_month`;
  - Tasks filters: `?status ?entity ?due ?scope ?deal ?view ?sequence`;
  - analytics scope and tab: `?window ?from ?to ?reps ?geo` and `/sales-analytics/:tab`;
  - quick-create: `?new=deal|prospect|meeting|task`;
  - meeting card anchors: `/meetings#id`;
  - the Account Sourcing hand-off: `?new=company&name=&returnTo=`;
  - OAuth return flags: `?gmail ?gmail_connected ?report_sender`;
  - login errors: `?error`.
- **localStorage:**
  - `beacon_token`, `beacon_impersonator_token`, `beacon_view_as_role`;
  - `beacon_theme`, `crm.sidebar.collapsed`, `beacon.search.recent`;
  - `crm.aircall.enabled`, `crm.aircall.offset`;
  - `zippy-launcher-xy`.
  - The prospects area adds `crm.contacts.tableColumns`, `account-sourcing-dismissed-batches` and scoped filter keys.
- **sessionStorage:** `beacon:stale-chunk-reload`.
- **Not persisted:**
  - the selected Settings tab;
  - meeting filters and page;
  - analytics tab-local controls (Funnel/Forecast/Incentive periods, views, rep pickers);
  - the Data room tab;
  - the open Zippy conversation;
  - pipeline search, tags, source, marketing, event, priority, health, close-date, next-step, activity, contacts and commit filters.

### Keyboard
- **Global shortcuts.** Ctrl/⌘+K opens global search. Ctrl/⌘+J toggles Zippy.
- **Dialogs (useDialog).** Every dialog closes on Esc, top-most first, and not while typing. Focus moves in on open, Tab is trapped inside, and focus returns to the opener on close (hooks/useDialog.ts).
- **Field and list keys:**
  - search palette: arrow keys move the selection;
  - Zippy composer: Enter sends, Shift+Enter adds a new line;
  - Enter saves inline edits: deal name, tags, bulk tag, event list, incentive target, renames;
  - Esc cancels reschedule, target and rename edits.
- **Inconsistencies.**
  - The performance-tab modals don't close on Esc.
  - The Tasks and Data room modals don't handle Esc.

### Mobile and responsive
- **Breakpoints:**
  - ≤1080 px: the sidebar becomes the bottom nav, Tasks switches to its compact list, the Settings nav becomes a grid, and the Zippy launcher lifts above the nav;
  - ≤768 px (`useMobileLayout`): the Pipeline mobile layout, full-screen drawers, the phone top bar, and tables (`.crm-table`) turn into stacked cards;
  - ≤480 px: some modals get compact padding.
- **Shared mobile patterns.**
  - Opt-in modal: `data-mobile-modal` gives a scrolling body and a sticky footer, with 40 px minimum button heights (index.css:2004, 2056).
  - The bottom nav hides whenever a dialog is open (SHL-036).
- **Mobile-only features:**
  - the pipeline prospect board (PIP-082 to PIP-094);
  - the push notification toggle (SET-096);
  - the `/dial` bridge (SHL-061).
- **Desktop-only features:**
  - pipeline filters, drag-and-drop, bulk actions, table view and CSV export;
  - task creation, pagination and the team queue on the Tasks page;
  - the Team link (no mobile entry).

### Theme and visual system
- **Dark mode.** Light/dark themes; dark mode is a whole-app CSS invert, not a real dark palette (index.css:199).
- **Styling.** Brand green accent; Plus Jakarta Sans font; reduced motion is respected (index.css:121). Pages mostly use inline styles, plus "refresh" stylesheets for the pipeline, analytics and prospects pages.
- **Install as an app.** The PWA theme colour and icons come from the manifest (SHL-007).

### Roles and access (how the UI and the server split the work)
- **The two "view as" modes behave differently.**
  - View as role (superadmin) swaps the role in the browser only. The server still sees the real user, so server-gated actions behave as the real role.
  - View as person is a real read-only token, and the server enforces it (SHL-019 to SHL-022).
- **UI gates mirror server checks:** AdminUser, manage_reports, manage_team, crm_import. Meeting intel buttons are visible to everyone, but the server enforces run_pre_meeting_intel (MTG-086, MTG-088, MTG-107).
- **Visibility rules:**
  - deals are visible and editable by everyone, and only delete is admin-only (PIP-004, DEA-053);
  - prospects are visible to everyone; the visibility allowlist has no effect (SET-007-D);
  - meetings are scoped for non-admins (MTG-019);
  - tasks on records you can't see are hidden (TSK-003).
- **The agency role is handled inconsistently.** It's missing from:
  - the view-as-role choices (components/layout/Layout.tsx:333);
  - the Team count cards (TEAM-004);
  - `canManageReports` (pages/Settings.tsx:295);
  - `canImportCrm` (pages/Pipeline.tsx:2384);
  - Team manage rights (pages/TeamManagement.tsx:83).
  - Meanwhile the permission matrix has an Agency column, and the server honours agency flags.
- **The marketing role** doesn't get the Marketing Inbound nav entry (SHL-031).

### Security and safety behaviours
- **Safe links.** `safeHref` and `SafeLink` block `javascript:` and `data:` links and open external links in a new tab with noopener. They are used by meeting intel, the data room, the timeline, Drive links, LinkedIn and Zippy output (lib/safeHref.ts:19; components/SafeLink.tsx).
- **Notes are cleaned.** Rich-text notes are sanitized with DOMPurify before display and before save (SHL-068).
- **Sign-in.** A one-time code is passed in the URL fragment and tied to the browser with a cookie (SHL-012). The token is stored in localStorage.
- **Outbound email safety.** Every scheduled report has a non-production recipient allowlist and a non-production send switch (SET-073, SET-081, SET-085).
- **Confirm before writing.** Zippy never writes without a confirm card, which guards against prompt injection from emails and files (ZIP-041, ZIP-044).
- **View-as limits.** Gmail, report-sender and Drive connect are refused while viewing as someone (SHL-022).

### API client conventions the rewrite must keep (or replace knowingly)
- **Marketing Inbound scoping.** Under `/marketing-inbound`, the shared list, summary, export and bulk-assign endpoints automatically get `origin=marketing` added (lib/api/core.ts:105-125).
- **Pickers load everything.** `requestAllPages` fetches every page (500 per page, up to 40 pages) so pickers and filters are never silently truncated (lib/api/core.ts:23).
- **Uploads.** Multipart uploads keep the browser's Content-Type and boundary.
- **Response headers.** `X-Beacon-Refresh-Mode` and `X-Beacon-Closed-Total` carry paging and refresh state for tasks.
- **Typed client.** Generated OpenAPI types exist (`types/generated.ts`), but the hand-written client and types are what the code uses.

### Integrations and where they surface (for traceability)
- **Google sign-in:** SHL-009 to SHL-012.
- **Gmail:**
  - shared inbox: SET-007 to SET-014;
  - personal sync: SET-020 to SET-024, SET-101 to SET-104;
  - reply and send from a deal: DEA-073 to DEA-077;
  - report sender: SET-015 to SET-018;
  - Zippy reads mail: ZIP-046.
- **Google Calendar:** personal sync, which feeds meetings (SET-020, SET-022, MTG-040). The shared Zippy calendar connect is dormant (SET-004-D).
- **Google Drive:**
  - knowledge folders: ZIP-065 to ZIP-080;
  - deal documents: DEA-084;
  - Zippy output documents: ZIP-037, ZIP-059;
  - pickers: SHL-069, SHL-070.
- **Aircall:**
  - softphone: CAL-001 to CAL-009;
  - Zippy "call X": ZIP-055;
  - activity source badges: PIP-088, DEA-065.
- **Web push:** SHL-055 to SHL-062, SET-094 to SET-099.
- **Instantly:**
  - prospect lanes and activity: PIP-083, PIP-088;
  - analytics: ANA-040;
  - cadence step: TSK-042;
  - positive-reply notifications: SHL-054.
- **tl;dv:** SET-088 to SET-092, MTG-040, MTG-057, MTG-111 to MTG-113.
- **Fireflies:** meeting source badge (MTG-040).
- **ClickUp:** PIP-080, PIP-081, SET-046, SET-047.
- **Hunter, Google News and web research:** MTG-080 to MTG-105.
- **AI models:**
  - Anthropic Claude: Zippy, meeting intel and story, call classification. Some meeting-intel UI copy still says "GPT-4o", but the services call Claude (app/services/pre_meeting_intelligence.py:677, 1076).
  - Whisper: call transcription (DEA-022).
- **RecoTap** is surfaced only on account pages (prospects and accounts inventory).
