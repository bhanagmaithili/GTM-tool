/** The badge scanner page (Zipp Scan) shown on Booth capture. It is a static page the CRM serves itself (frontend/public/booth-scan/index.html), so there is no other host to set up.
 * VITE_BOOTH_SCAN_URL only overrides it (a different page for a try-out); empty or unset means the built-in page. */
export const SCAN_APP_URL: string = import.meta.env.VITE_BOOTH_SCAN_URL || "/booth-scan/index.html";
