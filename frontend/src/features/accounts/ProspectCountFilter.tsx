import { Check, ChevronDown } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { Button, Input, Popover, PopoverContent, PopoverTrigger } from "@/shared/ui";

interface Range {
  pmin: string;
  pmax: string;
}

// Coverage at a glance: nobody yet (go find people), thin, working, well covered.
const PRESETS: (Range & { label: string })[] = [
  { label: "None yet", pmin: "", pmax: "0" },
  { label: "1 to 3", pmin: "1", pmax: "3" },
  { label: "4 to 10", pmin: "4", pmax: "10" },
  { label: "11 or more", pmin: "11", pmax: "" },
];

function rangeLabel({ pmin, pmax }: Range): string {
  if (pmin && pmax) return pmin === pmax ? pmin : `${pmin}–${pmax}`;
  if (pmax) return pmax === "0" ? "none" : `up to ${pmax}`;
  return pmin ? `${pmin}+` : "";
}

/** How many prospects an account has: presets for the usual questions, or any range. */
export function ProspectCountFilter({ value, onChange }: { value: Range; onChange: (range: Range) => void }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(value);
  const active = Boolean(value.pmin || value.pmax);
  const apply = (range: Range) => {
    onChange(range);
    setOpen(false);
  };
  const digits = (text: string) => text.replace(/\D/g, "").slice(0, 5);

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (next) setDraft(value);
        setOpen(next);
      }}
    >
      <PopoverTrigger
        className={cn(
          "inline-flex h-7 items-center gap-1 rounded-md border px-2 text-sm whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          active ? "border-line bg-surface-raised text-fg" : "border-dashed border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
        )}
      >
        <span className={cn(active && "text-fg-muted")}>Prospects</span>
        {active ? <span className="font-medium">{rangeLabel(value)}</span> : null}
        <ChevronDown className="size-3.5" />
      </PopoverTrigger>
      <PopoverContent className="w-60 p-1">
        {PRESETS.map((preset) => {
          const chosen = preset.pmin === value.pmin && preset.pmax === value.pmax;
          return (
            <button
              key={preset.label}
              type="button"
              role="menuitemradio"
              aria-checked={chosen}
              onClick={() => apply(chosen ? { pmin: "", pmax: "" } : preset)}
              className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay"
            >
              <Check className={cn("size-3.5", !chosen && "invisible")} />
              {preset.label}
            </button>
          );
        })}
        <form
          className="mt-1 flex items-end gap-2 border-t border-line-subtle px-2 pt-2 pb-1"
          onSubmit={(event) => {
            event.preventDefault();
            apply(draft);
          }}
        >
          <label className="flex flex-col gap-1 text-xs text-fg-muted">
            From
            <Input value={draft.pmin} inputMode="numeric" onChange={(event) => setDraft({ ...draft, pmin: digits(event.target.value) })} className="h-7 w-16" />
          </label>
          <label className="flex flex-col gap-1 text-xs text-fg-muted">
            To
            <Input value={draft.pmax} inputMode="numeric" onChange={(event) => setDraft({ ...draft, pmax: digits(event.target.value) })} className="h-7 w-16" />
          </label>
          <Button type="submit" size="sm">
            Apply
          </Button>
        </form>
        {active ? (
          <button type="button" onClick={() => apply({ pmin: "", pmax: "" })} className="w-full rounded-md px-2 py-1.5 text-left text-sm text-fg-muted hover:bg-surface-overlay hover:text-fg">
            Any number
          </button>
        ) : null}
      </PopoverContent>
    </Popover>
  );
}
