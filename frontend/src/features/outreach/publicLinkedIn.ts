import { safeLinkedIn } from "@/features/prospects/links";

/** A person's public LinkedIn page: a linkedin.com address (http or https, shown as https) under /in/<slug>. A Sales Navigator lead or a member id (/in/ACo...) is not one. */
export function publicLinkedIn(url: string | null | undefined): string | null {
  const safe = safeLinkedIn(url);
  if (!safe) return null;
  try {
    const parsed = new URL(safe);
    if (!/^\/in\/[^/]+/i.test(parsed.pathname) || /^\/in\/aco/i.test(parsed.pathname)) return null;
    parsed.protocol = "https:"; // Watchtower stores http://www... forms; the link we show is always https
    return parsed.toString();
  } catch {
    return null;
  }
}
