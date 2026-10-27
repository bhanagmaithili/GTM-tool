import { cn } from "@/shared/lib/cn";

interface SegmentedProps<Value extends string> {
  label: string;
  options: { value: Value; label: string }[];
  value: Value;
  onChange: (value: Value) => void;
  disabled?: boolean;
  className?: string;
}

/** Two or three mutually exclusive choices, e.g. My accounts | All accounts. */
export function Segmented<Value extends string>({ label, options, value, onChange, disabled, className }: SegmentedProps<Value>) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex h-7 shrink-0 items-center rounded-md bg-surface-overlay p-0.5", className)}>
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              "h-6 rounded-[5px] px-2.5 text-sm whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default",
              active ? "bg-surface font-medium text-fg shadow-card" : "text-fg-muted hover:text-fg",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
