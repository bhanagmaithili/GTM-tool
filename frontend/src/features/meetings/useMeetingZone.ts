import { useMemo } from "react";

import { usePreference } from "@/shared/session/preferences";

/** Saved per person on the server, so it follows them to every device. */
export const MEETING_ZONE_KEY = "meetings.timezone";

export function isZone(zone: unknown): zone is string {
  if (typeof zone !== "string" || !zone) return false;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: zone });
    return true;
  } catch {
    return false;
  }
}

/** The zone this browser is in. */
export const browserZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone;

/**
 * The zone the Meetings page reads times and days in: the one the person chose, else this browser's. Changing it moves the
 * day headings, the times and "Today" and "Tomorrow"; nothing else in the CRM reads it.
 */
export function useMeetingZone(): { zone: string; chosen: string | null; browser: string; setZone: (zone: string | null) => void } {
  const [stored, save] = usePreference<string | null>(MEETING_ZONE_KEY, null);
  const browser = useMemo(browserZone, []);
  const chosen = isZone(stored) ? stored : null;
  return { zone: chosen ?? browser, chosen, browser, setZone: save };
}
