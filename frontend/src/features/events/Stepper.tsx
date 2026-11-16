import { cn } from "@/shared/lib/cn";
import { humanise } from "./logistics/shared";

/** The event's stages in order, with the current one marked. A status outside the list gets its own chip, so the current one is never lost. */
export function Stepper({ stages, current, labels }: { stages: string[]; current: string; labels?: Record<string, string> }) {
  const at = stages.indexOf(current);
  const unknown = at < 0 && current ? current : null;
  return (
    <ol className="flex flex-wrap items-center gap-2" aria-label="Event stage" data-tour="event-stepper">
      {stages.map((stage, index) => (
        <li key={stage} aria-current={index === at ? "step" : undefined} className={cn("rounded-full border px-3 py-1 text-xs", index < at && "border-line bg-surface-muted text-fg-muted", index === at && "border-brand bg-brand-soft font-medium text-fg", index > at && "border-line-subtle text-fg-subtle")}>
          {labels?.[stage] ?? stage}
          {index < at ? <span className="sr-only"> (done)</span> : null}
          {index === at ? <span className="sr-only"> (current stage)</span> : null}
        </li>
      ))}
      {unknown ? (
        <li aria-current="step" className="rounded-full border border-brand bg-brand-soft px-3 py-1 text-xs font-medium text-fg">
          {humanise(unknown)}
          <span className="sr-only"> (current stage, not one of the usual stages)</span>
        </li>
      ) : null}
    </ol>
  );
}
