import { hopsOf, loopOf } from "./loopHops";

const TITLES: Record<string, string> = {
  "1 Sent to Watchtower": "The CRM told Watchtower to watch for this step",
  "2 Seen on LinkedIn": "Watchtower saw it on the LinkedIn page",
  "3 Confirmed in CRM": "The CRM marked the step done",
};

/** 1 Sent to Watchtower: received ✓   2 Seen on LinkedIn: not yet   3 Confirmed in CRM: waiting. Done is green, the first step not done amber, later ones muted. */
export function LoopLine({ item }: { item: object }) {
  const loop = loopOf(item);
  if (!loop) return null;
  const hours = (item as { channel?: string }).channel === "linkedin_connect" ? 24 : 72;
  return (
    <p aria-label="Watchtower loop" className="flex flex-wrap items-center gap-x-3 text-xs">
      {hopsOf(loop, hours).map((hop) => (
        <span key={hop.label} title={TITLES[hop.label]} className={hop.state === "ok" ? "text-success" : hop.state === "warn" ? "font-medium text-warning" : "text-fg-muted/60"}>
          {hop.label}: {hop.text}
          {hop.state === "ok" ? " ✓" : ""}
        </span>
      ))}
    </p>
  );
}
