import { safeLinkedIn } from "@/features/prospects/links";

/** A person's public LinkedIn page: a safe linkedin.com address under /in/<slug>. A Sales Navigator lead or a member id (/in/ACo...) is not one. */
export function publicLinkedIn(url: string | null | undefined): string | null {
  const safe = safeLinkedIn(url);
  if (!safe) return null;
  try {
    const { protocol, pathname } = new URL(safe);
    return protocol === "https:" && /^\/in\/[^/]+/i.test(pathname) && !/^\/in\/aco/i.test(pathname) ? safe : null;
  } catch {
    return null;
  }
}
