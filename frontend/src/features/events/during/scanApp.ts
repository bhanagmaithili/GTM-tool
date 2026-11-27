/** Where the badge scanner page ("Zippy Scan", frontend/booth-scan/index.html) is hosted: its own web address, NOT this site, so its outside scripts never run next to the CRM.
 * Empty until that page is put online; with it empty the Capture tab shows only the typed form. VITE_BOOTH_SCAN_URL overrides it for a local try-out.
 * When this is set for the live site, nginx.conf's Permissions-Policy must name the same origin for camera. */
export const SCAN_APP_URL: string = import.meta.env.VITE_BOOTH_SCAN_URL ?? "";
