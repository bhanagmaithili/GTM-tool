import { keepPreviousData } from "@tanstack/react-query";
import { Building2, CalendarDays, ChevronDown, Handshake, User } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useListAccounts } from "@/shared/api/generated/accounts/accounts";
import { useListCrmEvents } from "@/shared/api/generated/events/events";
import { useGetDealOptions, useListDeals } from "@/shared/api/generated/deals/deals";
import { useListPartnerAccounts } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { cn } from "@/shared/lib/cn";
import { formatDay, humanize } from "@/shared/lib/format";
import { useDebounced } from "@/shared/lib/useDebounced";
import { usePageWorkspace } from "@/shared/session/workspace";
import { Popover, PopoverContent, PopoverTrigger, SearchInput } from "@/shared/ui";

export interface PickedRecord {
  type: "contact" | "deal" | "company" | "event";
  id: string;
  name: string;
  subtitle?: string | null;
}

const ICONS = { contact: User, deal: Handshake, company: Building2, event: CalendarDays } as const;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li>
      <div className="px-2 pt-2 pb-1 text-xs font-medium text-fg-muted">{title}</div>
      <ul>{children}</ul>
    </li>
  );
}

type RecordType = PickedRecord["type"];
const ALL: RecordType[] = ["contact", "deal", "company"];
const NOUNS: Record<RecordType, string> = { contact: "prospects", deal: "deals", company: "accounts", event: "events" };
const SALES_TYPES: RecordType[] = ["contact", "deal", "company"];

/** Events matching what was typed, by name, from the events list (there are few); each shows its first day. Mounted only where events are offered. */
function EventGroup({ term, row, nothingElse }: { term: string; row: (record: PickedRecord) => ReactNode; nothingElse: boolean }) {
  const events = useListCrmEvents();
  const found = term.length < 2 ? [] : (events.data?.items ?? []).filter((event) => event.name.toLowerCase().includes(term.toLowerCase())).slice(0, 8);
  if (found.length) return <Group title="Events">{found.map((event) => row({ type: "event", id: event.id, name: event.name, subtitle: event.date_start ? formatDay(event.date_start) : null }))}</Group>;
  return term.length >= 2 && nothingElse && events.data ? <li className="px-2 py-3 text-center text-sm text-fg-muted">Nothing matches</li> : null;
}

interface Props {
  value: PickedRecord | null;
  onChange: (record: PickedRecord) => void;
  invalid?: boolean;
  /** Which kinds of record to offer (prospect, deal and account by default; "event" only where asked for). */
  types?: RecordType[];
  /** Only this account's deals, listed before anything is typed. */
  accountId?: string | null;
  placeholder?: string;
}

/** Pick a record by name: any prospect, deal or account, or just the kinds asked for. */
export function RecordPicker({ value, onChange, invalid, types = ALL, accountId, placeholder = "A prospect, deal or account" }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const term = useDebounced(query.trim(), 200);
  const enabled = open && term.length >= 2;
  const options = (type: RecordType) => ({ query: { enabled: enabled && types.includes(type), placeholderData: keepPreviousData } });
  const prospects = useListProspects({ q: term, origin: "all", limit: 5 }, options("contact"));
  // An account's deals show straight away: there are only a few.
  const accountDeals = Boolean(accountId) && types.includes("deal");
  const deals = useListDeals(
    { ...(term ? { q: term } : {}), ...(accountId ? { account_id: accountId } : {}) },
    { query: { enabled: open && types.includes("deal") && (term.length >= 2 || accountDeals), placeholderData: keepPreviousData } },
  );
  // In Partnerships the accounts offered are the ones Partnerships works, not the Sales list.
  const partner = usePageWorkspace() === "partner";
  const salesAccounts = useListAccounts({ q: term, limit: 5 }, { query: { enabled: enabled && types.includes("company") && !partner, placeholderData: keepPreviousData } });
  const partnerAccounts = useListPartnerAccounts({ q: term, limit: 5 }, { query: { enabled: enabled && types.includes("company") && partner, placeholderData: keepPreviousData } });
  const accounts = partner ? { data: partnerAccounts.data && { items: partnerAccounts.data.items.map((a) => ({ id: a.id, name: a.name, domain: a.domain })) } } : salesAccounts;
  const showDeals = (enabled || accountDeals) && types.includes("deal");
  // An account's deals are told apart by their stage, named as the pipeline names it.
  const stages = useGetDealOptions({ query: { enabled: open && accountDeals, staleTime: 5 * 60_000 } }).data?.stages;
  const stageLabel = (id: string) => stages?.find((stage) => stage.id === id)?.label ?? humanize(id);

  const withEvents = types.includes("event");
  const emptyOthers = enabled && [prospects, deals, accounts].every((list, index) => !types.includes(SALES_TYPES[index]) || (list.data && !list.data.items.length));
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
          <span className={cn("min-w-0 flex-1 truncate", !value && "text-fg-subtle")}>{value?.name ?? placeholder}</span>
          <ChevronDown aria-hidden className="size-3.5 text-fg-subtle" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[min(26rem,calc(100vw-2rem))] p-2">
        <SearchInput autoFocus value={query} onChange={setQuery} placeholder={`Search ${types.map((type) => NOUNS[type]).join(", ")}…`} aria-label="Search records" />
        <ul className="mt-1 max-h-72 overflow-y-auto">
          {term.length < 2 && !accountDeals ? <li className="px-2 py-3 text-center text-sm text-fg-muted">Type two letters or more</li> : null}
          {enabled && types.includes("contact") && prospects.data?.items.length ? (
            <Group title="Prospects">
              {prospects.data.items.map((p) => row({ type: "contact", id: p.id, name: p.name || "Unnamed", subtitle: p.account?.name ?? p.title }))}
            </Group>
          ) : null}
          {showDeals && deals.data?.items.length ? (
            <Group title={accountId ? "This account's deals" : "Deals"}>
              {deals.data.items.slice(0, accountId ? 10 : 5).map((d) => row({ type: "deal", id: d.id, name: d.name, subtitle: accountId ? stageLabel(d.stage) : d.account?.name }))}
            </Group>
          ) : null}
          {showDeals && accountDeals && deals.data && !deals.data.items.length && term.length < 2 ? <li className="px-2 py-3 text-center text-sm text-fg-muted">This account has no deals yet</li> : null}
          {enabled && types.includes("company") && accounts.data?.items.length ? (
            <Group title="Accounts">{accounts.data.items.map((a) => row({ type: "company", id: a.id, name: a.name, subtitle: a.domain }))}</Group>
          ) : null}
          {withEvents && enabled ? <EventGroup term={term} row={row} nothingElse={emptyOthers} /> : null}
          {!withEvents && emptyOthers ? <li className="px-2 py-3 text-center text-sm text-fg-muted">Nothing matches</li> : null}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
