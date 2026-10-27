/** Gmail's compose window addressed to the prospect: how the team emails today. */
export function gmailCompose(email: string): string {
  return `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(email)}`;
}

/** A dialable link: digits and a leading + only. */
export function telHref(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, "")}`;
}

/** A LinkedIn profile link, or null for anything that isn't a linkedin.com web address. */
export function safeLinkedIn(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(/^https?:\/\//i.test(url) ? url : `https://${url}`);
    const host = parsed.hostname.toLowerCase();
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
    return host === "linkedin.com" || host.endsWith(".linkedin.com") ? parsed.toString() : null;
  } catch {
    return null;
  }
}
