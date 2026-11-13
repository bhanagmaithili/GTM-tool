import * as PopoverPrimitive from "@radix-ui/react-popover";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, X } from "lucide-react";
import { useState } from "react";

import { listDesignations } from "@/shared/api/generated/prospects/prospects";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { useDebounced } from "@/shared/lib/useDebounced";
import { floatingSurface } from "@/shared/ui/overlay";
import { blankDesignation, hasDesignation, type DesignationScope, type DesignationValue } from "./designation";

const ROW = "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none";

interface Props extends DesignationScope {
  value: DesignationValue;
  onChange: (value: DesignationValue) => void;
  label?: string;
}

/**
 * The one Designation filter (job title) for every list of people: type words ("vice president") to list the titles that have them with how many
 * people each, tick titles, or Select all to keep the words as a rule, so people with a new matching title are included too.
 */
export function DesignationFilter({ value, onChange, sequence_id, label = "Designation" }: Props) {
  const [typed, setTyped] = useState("");
  const words = useDebounced(typed.trim(), 250);
  const found = useQuery({
    queryKey: ["designations", words, sequence_id ?? null],
    queryFn: () => listDesignations({ ...(words ? { q: words } : {}), ...(sequence_id ? { sequence_id } : {}) }),
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  });
  const options = found.data ?? [];
  const active = hasDesignation(value);
  const rule = value.contains.trim();
  const summary = [rule ? `contains ${rule}` : null, value.titles.length ? (value.titles.length === 1 ? value.titles[0] : `${value.titles.length} titles`) : null].filter(Boolean).join(" + ");
  const lower = (title: string) => title.toLowerCase();
  const picked = (title: string) => value.titles.some((t) => lower(t) === lower(title));
  const toggle = (title: string) => onChange({ ...value, titles: picked(title) ? value.titles.filter((t) => lower(t) !== lower(title)) : [...value.titles, title] });
  const total = options.reduce((sum, option) => sum + option.people, 0);

  return (
    <PopoverPrimitive.Root onOpenChange={(open) => !open && setTyped("")}>
      <div
        className={cn(
          "inline-flex h-7 max-w-72 items-center rounded-md border text-sm whitespace-nowrap",
          active ? "border-line bg-surface-raised text-fg hover:border-fg-subtle/50" : "border-dashed border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
        )}
      >
        <PopoverPrimitive.Trigger className="inline-flex h-full min-w-0 items-center gap-1 rounded-md px-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <span className={cn(active && "text-fg-muted")}>{label}</span>
          {active ? <span className="truncate font-medium">{summary}</span> : <ChevronDown className="size-3.5" />}
        </PopoverPrimitive.Trigger>
        {active ? (
          <button type="button" aria-label={`Clear ${label} filter`} onClick={() => onChange(blankDesignation)} className="mr-1 grid size-5 shrink-0 place-items-center rounded text-fg-subtle hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <X className="size-3" />
          </button>
        ) : null}
      </div>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content align="start" sideOffset={4} className={cn(floatingSurface, "w-80 p-1")}>
          <input
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder="Type a title, e.g. vice president"
            aria-label={`Search ${label}`}
            className="mb-1 h-8 w-full rounded-md border border-line bg-surface px-2 text-base outline-none placeholder:text-fg-subtle focus:border-accent focus:ring-3 focus:ring-ring-soft sm:text-sm"
          />
          {words && options.length ? (
            <button type="button" onClick={() => onChange({ ...value, contains: words })} className={cn(ROW, "font-medium")} disabled={rule === words}>
              <Check className={cn("size-3.5", rule !== words && "invisible")} />
              <span className="truncate">
                Select all {formatNumber(options.length)} titles with “{words}” ({formatNumber(total)} people)
              </span>
            </button>
          ) : null}
          {rule ? (
            <button type="button" onClick={() => onChange({ ...value, contains: "" })} className={ROW} aria-label={`Remove the rule: has ${rule}`}>
              <X className="size-3.5" />
              <span className="truncate">Rule: designation contains {rule}</span>
            </button>
          ) : null}
          <div className="max-h-72 overflow-y-auto">
            {found.isError ? <p className="px-2 py-1.5 text-sm text-danger">Couldn&apos;t load titles</p> : null}
            {!found.isError && !options.length ? <p className="px-2 py-1.5 text-sm text-fg-muted">{found.isFetching ? "Looking…" : "No titles"}</p> : null}
            {options.map((option) => {
              const checked = picked(option.title);
              return (
                <button key={option.title} type="button" role="menuitemcheckbox" aria-checked={checked} onClick={() => toggle(option.title)} className={ROW}>
                  <span className={cn("grid size-3.5 shrink-0 place-items-center rounded-[4px] border", checked ? "border-ink bg-ink text-ink-fg" : "border-fg-subtle/50")}>{checked ? <Check className="size-2.5" strokeWidth={3} /> : null}</span>
                  <span className="truncate">{option.title}</span>
                  <span className="ml-auto text-xs text-fg-subtle tabular-nums">{formatNumber(option.people)}</span>
                </button>
              );
            })}
          </div>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
