import * as PopoverPrimitive from "@radix-ui/react-popover";
import { ChevronDown, X } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";
import { floatingSurface } from "@/shared/ui/overlay";

interface Props {
  /** The words, or "" when the filter is off. */
  value: string;
  onChange: (value: string) => void;
  label: string;
  placeholder: string;
}

/** A plain text filter: "Designation contains vice president". A chip when off or on; click it, type words, press Enter. */
export function ContainsFilter({ value, onChange, label, placeholder }: Props) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(value);
  const active = value.trim() !== "";
  const commit = () => {
    onChange(typed.trim());
    setOpen(false);
  };
  return (
    <PopoverPrimitive.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) setTyped(value);
      }}
    >
      <div className={cn("inline-flex h-7 max-w-72 items-center rounded-md border text-sm whitespace-nowrap", active ? "border-line bg-surface-raised text-fg hover:border-fg-subtle/50" : "border-dashed border-line text-fg-muted hover:border-fg-subtle hover:text-fg")}>
        <PopoverPrimitive.Trigger className="inline-flex h-full min-w-0 items-center gap-1 rounded-md px-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <span className={cn(active && "text-fg-muted")}>{label}</span>
          {active ? <span className="truncate font-medium">contains {value}</span> : <ChevronDown className="size-3.5" />}
        </PopoverPrimitive.Trigger>
        {active ? (
          <button type="button" aria-label={`Clear ${label} filter`} onClick={() => onChange("")} className="mr-1 grid size-5 shrink-0 place-items-center rounded text-fg-subtle hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <X className="size-3" />
          </button>
        ) : null}
      </div>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content align="start" sideOffset={4} className={cn(floatingSurface, "flex w-72 flex-col gap-2 p-2")}>
          <label className="text-xs text-fg-muted" htmlFor={`contains-${label}`}>
            {label} contains
          </label>
          <input
            id={`contains-${label}`}
            autoFocus
            value={typed}
            maxLength={100}
            onChange={(event) => setTyped(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && commit()}
            placeholder={placeholder}
            aria-label={`${label} contains`}
            className="h-8 w-full rounded-md border border-line bg-surface px-2 text-base outline-none placeholder:text-fg-subtle focus:border-accent focus:ring-3 focus:ring-ring-soft sm:text-sm"
          />
          <div className="flex justify-end">
            <Button size="sm" variant="primary" onClick={commit}>
              Apply
            </Button>
          </div>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
