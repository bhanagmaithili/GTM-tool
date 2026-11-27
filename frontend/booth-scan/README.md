# Booth scanner page ("Zippy Scan")

`index.html` is the badge scanner, with one addition: after a lead is saved it hands the lead to the CRM page that frames it, and takes the event name from that page. It talks only to the CRM addresses listed at the top of its script (`CRM_ORIGINS`).

It is **not** served by the CRM. It loads outside scripts (Tailwind, a QR reader, Font Awesome) and calls Google Gemini from the browser, so it must live on its own web address, never next to the CRM.

To turn it on:
1. Put this folder online as a static site (for example drag the folder onto https://app.netlify.com/drop). Open its address once to check it loads.
2. Set `SCAN_APP_URL` in `src/features/events/during/scanApp.ts` to that address.
3. Add the same address to the camera permission in `nginx.conf` (`$permissions_policy`: `camera=(self "https://that-address")`).
4. Rebuild and deploy the frontend.

Each person pastes their own Gemini API key in the scanner's Profile the first time; it stays in that browser.
