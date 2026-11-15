import { useRef } from "react";

import { cn } from "@/shared/lib/cn";
import { useSlidingIndicator } from "./motion";
import { Tooltip } from "./overlay";

interface SegmentedProps<Value extends string> {
  label: string;
  /** ``hint`` shows on hover: what the choice means. */
  options: { value: Value; label: string; hint?: string }[];
  value: Value;
  onChange: (value: Value) => void;
  disabled?: boolean;
  className?: string;
  /** Equal-width buttons that share the row and shorten a long label instead of pushing a neighbour out. */
  fill?: boolean;
}

const PILL = "[role='radio'][aria-checked='true'] > [data-segment-pill]";

/** Two or three mutually exclusive choices, e.g. My accounts | All accounts. The pill slides to the new choice. */
export function Segmented<Value extends string>({ label, options, value, onChange, disabled, className, fill }: SegmentedProps<Value>) {
  const group = useRef<HTMLDivElement>(null);
  useSlidingIndicator(group, PILL);
  return (
    <div
      ref={group}
      role="radiogroup"
      aria-label={label}
      className={cn("inline-flex h-7 shrink-0 items-center rounded-md bg-surface-overlay p-0.5", fill && "w-full min-w-0", disabled && "opacity-60", className)}
    >
      {options.map((option) => {
        const active = option.value === value;
        const button = (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              "relative isolate h-6 rounded-sm px-2.5 text-sm whitespace-nowrap transition-colors duration-(--ui-duration-fast)",
              fill && "min-w-0 flex-1 basis-0 truncate px-1",
              "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:cursor-default",
              active ? "font-medium text-fg" : "text-fg-muted enabled:hover:text-fg",
            )}
          >
            <span
              aria-hidden
              data-segment-pill
              className={cn("absolute inset-0 -z-10 origin-left rounded-sm bg-surface shadow-card dark:bg-line", !active && "opacity-0")}
            />
            {option.label}
          </button>
        );
        return option.hint ? (
          <Tooltip key={option.value} content={option.hint}>
            {button}
          </Tooltip>
        ) : (
          button
        );
      })}
    </div>
  );
}
