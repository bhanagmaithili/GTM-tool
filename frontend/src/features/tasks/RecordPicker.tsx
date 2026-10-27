import { keepPreviousData } from "@tanstack/react-query";
import { Building2, ChevronDown, Handshake, User } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useListAccounts } from "@/shared/api/generated/accounts/accounts";
import { useListDeals } from "@/shared/api/generated/deals/deals";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { cn } from "@/shared/lib/cn";
import { useDebounced } from "@/shared/lib/useDebounced";
import { Popover, PopoverContent, PopoverTrigger, SearchInput } from "@/shared/ui";

export interface PickedRecord {
  type: "contact" | "deal" | "company";
  id: string;
  name: string;
  subtitle?: string | null;
}

const ICONS = { contact: User, deal: Handshake, company: Building2 } as const;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li>
      <div className="px-2 pt-2 pb-1 text-xs font-medium text-fg-muted">{title}</div>
      <ul>{children}</ul>
    </li>
  );
}

interface Props {
  value: PickedRecord | null;
  onChange: (record: PickedRecord) => void;
  invalid?: boolean;
}

/** Pick what a task is about: any prospect, deal or account, by name. */
export function RecordPicker({ value, onChange, invalid }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const term = useDebounced(query.trim(), 200);
  const enabled = open && term.length >= 2;
  const options = { query: { enabled, placeholderData: keepPreviousData } };
  const prospects = useListProspects({ q: term, origin: "all", limit: 5 }, options);
  const deals = useListDeals({ q: term }, options);
  const accounts = useListAccounts({ q: term, limit: 5 }, options);

  const pick = (record: PickedRecord) => {
    onChange(record);
    setOpen(false);
  };
  const row = (record: PickedRecord) => {
    const Icon = ICONS[record.type];
    return (
      <li key={`${record.type}:${record.id}`}>
        <button type="button" onClick={() => pick(record)} className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-surface-overlay">
          <Icon aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
          <span className="min-w-0 flex-1 truncate text-fg">{record.name}</span>
          {record.subtitle ? <span className="max-w-[45%] truncate text-xs text-fg-subtle">{record.subtitle}</span> : null}
        </button>
      </li>
    );
  };
  const Icon = value ? ICONS[value.type] : null;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-invalid={invalid || undefined}
          className={cn(
            "flex h-8 w-full items-center gap-2 rounded-md border bg-surface px-2.5 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            invalid ? "border-danger" : "border-line",
          )}
        >
          {Icon ? <Icon aria-hidden className="size-3.5 text-fg-subtle" /> : null}
          <span className={cn("min-w-0 flex-1 truncate", !value && "text-fg-subtle")}>{value?.name ?? "A prospect, deal or account"}</span>
          <ChevronDown aria-hidden className="size-3.5 text-fg-subtle" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[min(26rem,calc(100vw-2rem))] p-2">
        <SearchInput autoFocus value={query} onChange={setQuery} placeholder="Search prospects, deals, accounts…" aria-label="Search records" />
        <ul className="mt-1 max-h-72 overflow-y-auto">
          {term.length < 2 ? <li className="px-2 py-3 text-center text-sm text-fg-muted">Type two letters or more</li> : null}
          {enabled && prospects.data?.items.length ? (
            <Group title="Prospects">
              {prospects.data.items.map((p) => row({ type: "contact", id: p.id, name: p.name || "Unnamed", subtitle: p.account?.name ?? p.title }))}
            </Group>
          ) : null}
          {enabled && deals.data?.items.length ? (
            <Group title="Deals">{deals.data.items.slice(0, 5).map((d) => row({ type: "deal", id: d.id, name: d.name, subtitle: d.account?.name }))}</Group>
          ) : null}
          {enabled && accounts.data?.items.length ? (
            <Group title="Accounts">{accounts.data.items.map((a) => row({ type: "company", id: a.id, name: a.name, subtitle: a.domain }))}</Group>
          ) : null}
          {enabled && prospects.data && deals.data && accounts.data && !prospects.data.items.length && !deals.data.items.length && !accounts.data.items.length ? (
            <li className="px-2 py-3 text-center text-sm text-fg-muted">Nothing matches</li>
          ) : null}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
