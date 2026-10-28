import * as PopoverPrimitive from "@radix-ui/react-popover";
import { Check, ChevronDown, X } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import type { TagColor } from "./feedback";
import { floatingSurface } from "./overlay";

export interface MultiSelectOption {
  value: string;
  label: string;
  /** A colour dot, matching the tag the value shows as in lists. */
  color?: TagColor;
}

interface MultiSelectProps {
  label: string;
  options: MultiSelectOption[];
  value: string[];
  onChange: (value: string[]) => void;
}

const DOT: Record<TagColor, string> = {
  gray: "bg-tag-gray-fg",
  blue: "bg-tag-blue-fg",
  green: "bg-tag-green-fg",
  amber: "bg-tag-amber-fg",
  red: "bg-tag-red-fg",
  purple: "bg-tag-purple-fg",
  pink: "bg-tag-pink-fg",
  teal: "bg-tag-teal-fg",
  orange: "bg-tag-orange-fg",
};

// One row in a filter's list: the pointer and the keyboard highlight it the same way.
const OPTION =
  "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay active:bg-line " +
  "focus-visible:bg-surface-overlay focus-visible:outline-none";

interface SelectChipProps {
  label: string;
  /** The first option is the default; choosing it shows the chip as unused. */
  options: MultiSelectOption[];
  value: string;
  onChange: (value: string) => void;
}

/** A single-choice filter chip, in the same style as MultiSelect. */
export function SelectChip({ label, options, value, onChange }: SelectChipProps) {
  const [open, setOpen] = useState(false);
  const fallback = options[0];
  const current = options.find((option) => option.value === value) ?? fallback;
  const active = current !== fallback;
  return (
    <PopoverPrimitive.Root open={open} onOpenChange={setOpen}>
      <PopoverPrimitive.Trigger
        className={cn(
          "inline-flex h-7 items-center gap-1 rounded-md border px-2 text-sm whitespace-nowrap motion-press focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          active ? "border-line bg-surface-raised text-fg hover:border-fg-subtle/50" : "border-dashed border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
        )}
      >
        <span className={cn(active && "text-fg-muted")}>{label}</span>
        {active ? <span className="font-medium">{current.label}</span> : null}
        <ChevronDown className="size-3.5" />
      </PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          align="start"
          sideOffset={4}
          className={cn(floatingSurface, "w-56 p-1")}
        >
          {options.map((option) => (
            <button
              key={option.value}
              type="button"
              role="menuitemradio"
              aria-checked={option.value === current.value}
              onClick={() => {
                onChange(option.value);
                setOpen(false);
              }}
              className={OPTION}
            >
              <Check className={cn("size-3.5", option.value !== current.value && "invisible")} />
              <span className="truncate">{option.label}</span>
            </button>
          ))}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}

/** A filter chip: dashed when unused; shows the chosen values, with a clear button, when set. */
export function MultiSelect({ label, options, value, onChange }: MultiSelectProps) {
  const [query, setQuery] = useState("");
  const toggle = (option: string) => onChange(value.includes(option) ? value.filter((v) => v !== option) : [...value, option]);
  const active = value.length > 0;
  const chosen = options.filter((option) => value.includes(option.value)).map((option) => option.label);
  const summary = chosen.length > 2 ? `${chosen.slice(0, 2).join(", ")} +${chosen.length - 2}` : chosen.join(", ");
  const visible = query ? options.filter((option) => option.label.toLowerCase().includes(query.toLowerCase())) : options;

  return (
    <PopoverPrimitive.Root onOpenChange={(open) => !open && setQuery("")}>
      <div
        className={cn(
          "inline-flex h-7 max-w-72 items-center rounded-md border text-sm whitespace-nowrap transition-colors duration-(--ui-duration-fast)",
          active ? "border-line bg-surface-raised text-fg hover:border-fg-subtle/50" : "border-dashed border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
        )}
      >
        <PopoverPrimitive.Trigger className="inline-flex h-full min-w-0 items-center gap-1 rounded-md px-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <span className={cn(active && "text-fg-muted")}>{label}</span>
          {active ? <span className="truncate font-medium">{summary || `${value.length} selected`}</span> : <ChevronDown className="size-3.5" />}
        </PopoverPrimitive.Trigger>
        {active ? (
          <button
            type="button"
            aria-label={`Clear ${label} filter`}
            onClick={() => onChange([])}
            className="mr-1 grid size-5 shrink-0 place-items-center rounded text-fg-subtle hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <X className="size-3" />
          </button>
        ) : null}
      </div>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          align="start"
          sideOffset={4}
          className={cn(floatingSurface, "w-64 p-1")}
        >
          {options.length > 7 ? (
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={`Search ${label.toLowerCase()}…`}
              aria-label={`Search ${label}`}
              className="mb-1 h-8 w-full rounded-md border border-line bg-surface px-2 text-base transition-[border-color,box-shadow] outline-none placeholder:text-fg-subtle focus:border-accent focus:ring-3 focus:ring-ring-soft sm:text-sm"
            />
          ) : null}
          <div className="max-h-72 overflow-y-auto">
            {visible.length === 0 ? <p className="px-2 py-1.5 text-sm text-fg-muted">No options</p> : null}
            {visible.map((option) => {
              const checked = value.includes(option.value);
              return (
                <button
                  key={option.value}
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={checked}
                  onClick={() => toggle(option.value)}
                  className={OPTION}
                >
                  <span
                    className={cn(
                      "grid size-3.5 shrink-0 place-items-center rounded-[4px] border transition-colors duration-(--ui-duration-fast)",
                      checked ? "border-ink bg-ink text-ink-fg" : "border-fg-subtle/50",
                    )}
                  >
                    {checked ? <Check className="size-2.5" strokeWidth={3} /> : null}
                  </span>
                  {option.color ? <span aria-hidden className={cn("size-2 shrink-0 rounded-full", DOT[option.color])} /> : null}
                  <span className="truncate">{option.label}</span>
                </button>
              );
            })}
          </div>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
