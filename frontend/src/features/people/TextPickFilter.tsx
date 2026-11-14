import * as PopoverPrimitive from "@radix-ui/react-popover";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, X } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { useDebounced } from "@/shared/lib/useDebounced";
import { floatingSurface } from "@/shared/ui/overlay";
import { blankDesignation as blank, hasDesignation as has, type DesignationValue } from "./designation";

export interface PickOption {
  text: string;
  count: number;
}

const ROW = "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none";

interface Props {
  value: DesignationValue;
  onChange: (value: DesignationValue) => void;
  label: string;
  placeholder: string;
  /** What the picked rule is called in the list: "Rule: designation contains vice president". */
  noun: string;
  /** What the options are, and what each count counts: "titles", "people". */
  many: string;
  unit: string;
  /** Cache key parts: which list and its scope. */
  cacheKey: unknown[];
  fetchOptions: (words: string) => Promise<PickOption[]>;
}

/**
 * A searchable pick list over free text (job titles, industries): type words to list the texts that have them with how many each, tick some,
 * or Select all to keep the words as one rule, so new rows with a matching text are included too.
 */
export function TextPickFilter({ value, onChange, label, placeholder, noun, many, unit, cacheKey, fetchOptions }: Props) {
  const [typed, setTyped] = useState("");
  const words = useDebounced(typed.trim(), 250);
  const found = useQuery({
    queryKey: [...cacheKey, words],
    queryFn: () => fetchOptions(words),
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  });
  const options = found.data ?? [];
  const active = has(value);
  const rule = value.contains.trim();
  const summary = [rule ? `contains ${rule}` : null, value.titles.length ? (value.titles.length === 1 ? value.titles[0] : `${value.titles.length} ${many}`) : null].filter(Boolean).join(" + ");
  const lower = (title: string) => title.toLowerCase();
  const picked = (title: string) => value.titles.some((t) => lower(t) === lower(title));
  const toggle = (title: string) => onChange({ ...value, titles: picked(title) ? value.titles.filter((t) => lower(t) !== lower(title)) : [...value.titles, title] });
  const total = options.reduce((sum, option) => sum + option.count, 0);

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
          <button type="button" aria-label={`Clear ${label} filter`} onClick={() => onChange(blank)} className="mr-1 grid size-5 shrink-0 place-items-center rounded text-fg-subtle hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <X className="size-3" />
          </button>
        ) : null}
      </div>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content align="start" sideOffset={4} className={cn(floatingSurface, "w-80 p-1")}>
          <input
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder={placeholder}
            aria-label={`Search ${label}`}
            className="mb-1 h-8 w-full rounded-md border border-line bg-surface px-2 text-base outline-none placeholder:text-fg-subtle focus:border-accent focus:ring-3 focus:ring-ring-soft sm:text-sm"
          />
          {words && options.length ? (
            <button type="button" onClick={() => onChange({ ...value, contains: words })} className={cn(ROW, "font-medium")} disabled={rule === words}>
              <Check className={cn("size-3.5", rule !== words && "invisible")} />
              <span className="truncate">
                Select all {formatNumber(options.length)} {many} with “{words}” ({formatNumber(total)} {unit})
              </span>
            </button>
          ) : null}
          {rule ? (
            <button type="button" onClick={() => onChange({ ...value, contains: "" })} className={ROW} aria-label={`Remove the rule: has ${rule}`}>
              <X className="size-3.5" />
              <span className="truncate">Rule: {noun} contains {rule}</span>
            </button>
          ) : null}
          <div className="max-h-72 overflow-y-auto">
            {found.isError ? <p className="px-2 py-1.5 text-sm text-danger">Couldn&apos;t load {many}</p> : null}
            {!found.isError && !options.length ? <p className="px-2 py-1.5 text-sm text-fg-muted">{found.isFetching ? "Looking…" : `No ${many}`}</p> : null}
            {options.map((option) => {
              const checked = picked(option.text);
              return (
                <button key={option.text} type="button" role="menuitemcheckbox" aria-checked={checked} onClick={() => toggle(option.text)} className={ROW}>
                  <span className={cn("grid size-3.5 shrink-0 place-items-center rounded-[4px] border", checked ? "border-ink bg-ink text-ink-fg" : "border-fg-subtle/50")}>{checked ? <Check className="size-2.5" strokeWidth={3} /> : null}</span>
                  <span className="truncate">{option.text}</span>
                  <span className="ml-auto text-xs text-fg-subtle tabular-nums">{formatNumber(option.count)}</span>
                </button>
              );
            })}
          </div>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
