import { hopsOf, loopOf } from "./loopHops";

/** CRM to Watchtower: received ✓ / Watchtower saw it ✓ / CRM confirmed ✓, with the first hop that is not done in the warning colour and why. */
export function LoopLine({ item }: { item: object }) {
  const loop = loopOf(item);
  if (!loop) return null;
  const hours = (item as { channel?: string }).channel === "linkedin_connect" ? 24 : 72;
  return (
    <p aria-label="Watchtower loop" className="flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
      {hopsOf(loop, hours).map((hop, index) => (
        <span key={hop.label} className={hop.state === "warn" ? "font-medium text-warning" : undefined}>
          {index ? <span aria-hidden> / </span> : null}
          {hop.label}
          {hop.state === "ok" ? `${hop.done ? `: ${hop.done}` : ""} ✓` : hop.state === "warn" ? `: ${hop.reason}` : ""}
        </span>
      ))}
    </p>
  );
}
