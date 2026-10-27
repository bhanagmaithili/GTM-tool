import * as PopoverPrimitive from "@radix-ui/react-popover";
import { Check, ChevronDown } from "lucide-react";

import { cn } from "@/shared/lib/cn";

export interface MultiSelectOption {
  value: string;
  label: string;
}

interface MultiSelectProps {
  label: string;
  options: MultiSelectOption[];
  value: string[];
  onChange: (value: string[]) => void;
}

/** A compact filter: a button showing the selection count, opening a checklist. */
export function MultiSelect({ label, options, value, onChange }: MultiSelectProps) {
  const toggle = (option: string) =>
    onChange(value.includes(option) ? value.filter((v) => v !== option) : [...value, option]);
  const active = value.length > 0;
  return (
    <PopoverPrimitive.Root>
      <PopoverPrimitive.Trigger
        className={cn(
          "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-sm whitespace-nowrap",
          active ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-fg-muted hover:text-fg",
        )}
      >
        {label}
        {active ? <span className="rounded bg-accent px-1 text-xs text-accent-fg">{value.length}</span> : null}
        <ChevronDown className="h-3.5 w-3.5" />
      </PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          data-ui=""
          align="start"
          sideOffset={4}
          className="z-[310] max-h-80 w-60 overflow-y-auto rounded-lg border border-line bg-surface p-1 font-ui shadow-pop"
        >
          {options.length === 0 ? <p className="px-2 py-1.5 text-sm text-fg-muted">No options</p> : null}
          {options.map((option) => {
            const checked = value.includes(option.value);
            return (
              <button
                key={option.value}
                type="button"
                role="menuitemcheckbox"
                aria-checked={checked}
                onClick={() => toggle(option.value)}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm text-fg hover:bg-surface-overlay"
              >
                <span
                  className={cn(
                    "flex h-4 w-4 items-center justify-center rounded border",
                    checked ? "border-accent bg-accent text-accent-fg" : "border-line",
                  )}
                >
                  {checked ? <Check className="h-3 w-3" /> : null}
                </span>
                <span className="truncate">{option.label}</span>
              </button>
            );
          })}
          {active ? (
            <button
              type="button"
              onClick={() => onChange([])}
              className="mt-1 w-full rounded-md px-2 py-1.5 text-left text-xs text-fg-muted hover:bg-surface-overlay"
            >
              Clear
            </button>
          ) : null}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
