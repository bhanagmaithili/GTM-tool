import { cn } from "@/shared/lib/cn";

/** The event's stages in order, with the current one marked. */
export function Stepper({ stages, current }: { stages: string[]; current: string }) {
  const at = stages.indexOf(current);
  return (
    <ol className="flex flex-wrap items-center gap-2" aria-label="Event stage" data-tour="event-stepper">
      {stages.map((stage, index) => (
        <li key={stage} aria-current={index === at ? "step" : undefined} className={cn("rounded-full border px-3 py-1 text-xs", index < at && "border-line bg-surface-muted text-fg-muted", index === at && "border-brand bg-brand-soft font-medium text-fg", index > at && "border-line-subtle text-fg-subtle")}>
          {stage}
        </li>
      ))}
    </ol>
  );
}
