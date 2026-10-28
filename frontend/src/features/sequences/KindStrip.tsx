import { cn } from "@/shared/lib/cn";
import { KIND_ICON, KIND_LABEL, KIND_TINT } from "./stepCopy";

/** A sequence at a glance: one small icon per step, in order. */
export function KindStrip({ kinds, max = 10, className }: { kinds: string[]; max?: number; className?: string }) {
  const shown = kinds.slice(0, max);
  return (
    <span className={cn("inline-flex items-center gap-0.5", className)} aria-label={kinds.length ? kinds.map((kind) => KIND_LABEL[kind] ?? kind).join(", ") : "No steps"}>
      {shown.map((kind, index) => {
        const Icon = KIND_ICON[kind];
        return (
          <span key={index} aria-hidden className={cn("grid size-5 place-items-center rounded [&_svg]:size-3", KIND_TINT[kind])}>
            {Icon ? <Icon /> : null}
          </span>
        );
      })}
      {kinds.length > max ? <span className="ml-1 text-xs text-fg-subtle">+{kinds.length - max}</span> : null}
    </span>
  );
}
