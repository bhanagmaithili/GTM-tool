/** 'Link for CTA button names' on a Framer slot: one JSON object, each key a route name the agent uses on a call to action (demo_request), each value a full https:// address. Checked as the CRM checks it on save, so the box can say what is wrong before saving. */
export const CTA_LINKS_EXAMPLE = '{"demo_request": "https://www.beacon.li/contact-us"}';
const HTTPS = /^https:\/\/[^\s/$.?#]\S*$/i;

/** Plain words about what is wrong, or null when the text is fine (or empty: nothing is linked). */
export function checkCtaLinks(text: string): string | null {
  const value = text.trim();
  if (!value) return null;
  let data: unknown;
  try {
    data = JSON.parse(value);
  } catch (error) {
    return `This must be a JSON object such as ${CTA_LINKS_EXAMPLE}. It is not valid JSON (${error instanceof Error ? error.message : "unreadable"}).`;
  }
  if (typeof data !== "object" || data === null || Array.isArray(data)) return `This must be a JSON object such as ${CTA_LINKS_EXAMPLE}, not a list or a single value.`;
  for (const [name, address] of Object.entries(data)) {
    if (!name.trim()) return "Each button name (the part before the colon) needs a name, such as demo_request.";
    if (typeof address !== "string" || !HTTPS.test(address.trim())) return `The link for "${name}" must be a full https:// address (not http://, a path such as /demo, or javascript:).`;
  }
  return null;
}
