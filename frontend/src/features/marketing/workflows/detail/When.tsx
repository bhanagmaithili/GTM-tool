import { useViewerZone } from "@/features/marketing/review/useViewerZone";
import { stamp } from "@/features/marketing/review/utcTime";

/** A stored time as the CRM shows every time to a person: in THEIR zone (Settings > Work time zone when they chose one, else the browser's zone, else IST for a browser that says UTC: never bare UTC), the zone named ("IST"). The server stores UTC with no offset; stamp() reads that as UTC. The zone is in the tooltip. */
export function When({ value }: { value: string }) {
  const zone = useViewerZone();
  return <span title={`Shown in your time zone: ${zone}`}>{stamp(value)}</span>;
}
