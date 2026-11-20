import { useGetWorkTimezone } from "@/shared/api/generated/me/me";

import { setViewerZone, viewerZone } from "./utcTime";

/** The zone this person's times are shown in: their work zone from Settings when they chose one, else their browser's zone, else IST (never bare UTC). */
export function useViewerZone(): string {
  const { data } = useGetWorkTimezone({ query: { staleTime: 5 * 60_000 } });
  setViewerZone(data?.work_timezone);
  return viewerZone();
}
