import { plainMessage } from "@/shared/ui/messageFormat";

/** Gmail's compose window addressed to the prospect: how the team emails today. */
export function gmailCompose(email: string): string {
  return `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(email)}`;
}

/** How much of a body a Gmail link carries; a longer address gets refused. */
export const MAX_GMAIL_BODY = 6000;

/** A Gmail draft in the rep's own mailbox: to, subject and body filled in, nothing sent. */
export function gmailDraft({ to, cc, subject, body }: { to: string[]; cc?: string[]; subject?: string | null; body?: string | null }): string {
  const params = new URLSearchParams({ view: "cm", fs: "1", to: to.join(",") });
  if (cc?.length) params.set("cc", cc.join(","));
  if (subject) params.set("su", subject);
  if (body) params.set("body", plainMessage(body).slice(0, MAX_GMAIL_BODY));
  return `https://mail.google.com/mail/?${params.toString()}`;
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
