import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

/** A pick-one chip, the same as the timeline's filters in the CRM. */
export function Chip({ pressed, onClick, disabled, children }: { pressed: boolean; onClick: () => void; disabled?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors disabled:opacity-60",
        pressed ? "border-accent/40 bg-accent-soft text-fg" : "border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
      )}
    >
      {children}
    </button>
  );
}
