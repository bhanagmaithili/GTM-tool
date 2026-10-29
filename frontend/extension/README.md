# Beacon CRM for Chrome

A floating popup under the toolbar icon, built from the CRM's own components and theme, and a small badge that bring the CRM to LinkedIn and to any company's website. There's no side panel.

- **LinkedIn profile:** whether the person is in the CRM, who owns them (with a warning when a teammate does), and one tap to log a LinkedIn step: request sent, InMail, accepted, followed up, meeting booked. A profile that isn't on file is matched by name ("Is this them?"), or added to its account.
- **LinkedIn company page, job post, any company website:** the account, its deal stage and everyone working it; add the company if it's missing (from its About tab, with its website, industry, size, headquarters and overview); fill in what an existing account is missing; save the page as a buying signal (a job post is "Hiring").
- **A profile whose company isn't in the CRM:** add the person and the company in one step; a work email gives the company's website.
- **Anywhere:** search accounts, prospects and deals.

The badge can be turned off with the × that appears on hover, or "Show badge on LinkedIn" in the popup's menu; while it's off, nothing on LinkedIn is looked up.

It reads only the page the rep is on, and only acts on a click. It never collects profiles, sends LinkedIn messages or connection requests, or reads the LinkedIn inbox.

## Signing in

There's nothing to sign in to or out of. When someone is signed in to the CRM in any tab, the extension takes a session of its own from it (`POST /api/v1/auth/extension/token`), renews it while it's in use, and takes it again if it's ever lost; signing out of the CRM signs it out. A view-as session never reaches the extension. Connecting is logged in the access log ("Connected the Chrome extension"), and edits made through it read "Chrome extension" in a prospect's history.

## Build

```bash
cd frontend
node extension/build.mjs staging       # or local, production
```

Output: `dist-extension/<target>/` (load it unpacked) and `dist-extension/beacon-crm-<target>-<version>.zip` (for the Chrome Web Store). Each build points at one CRM: local is `localhost:18080` with the API on `localhost:18000`, staging is `gtm.staging2.beacon.li`, production is `gtm.beacon.li`. Bump `version` in `extension/manifest.json` for every upload.

## Try it

1. `chrome://extensions`, turn on Developer mode, **Load unpacked**, pick `dist-extension/staging`.
2. Sign in to the CRM in a tab. The extension signs in within a few seconds; Settings → Connections shows "Chrome extension: Signed in".
3. Open a LinkedIn profile: the badge sits bottom right. Click it, the toolbar icon, or press Alt+Shift+B, for the popup.

## Roll out to the team

1. Publish the production zip to the Chrome Web Store as **Private** to the beacon.li domain (Developer Dashboard → Distribution → Visibility: Private).
2. In the Google Workspace admin console: Devices → Chrome → Apps & extensions → Users & browsers → add it by its ID → **Force install + pin to browser toolbar**.

Everyone signed in to Chrome with their beacon.li account then has it, pinned, with nothing to set up.
