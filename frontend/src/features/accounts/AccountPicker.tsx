import { keepPreviousData } from "@tanstack/react-query";
import { Building2, ChevronDown } from "lucide-react";
import { useState } from "react";

import { useListAccounts } from "@/shared/api/generated/accounts/accounts";
import { useListPartnerAccounts } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { cn } from "@/shared/lib/cn";
import { useDebounced } from "@/shared/lib/useDebounced";
import { usePageWorkspace } from "@/shared/session/workspace";
import { Avatar, Popover, PopoverContent, PopoverTrigger, SearchInput } from "@/shared/ui";

export interface PickedAccount {
  id: string;
  name: string;
  /** Known once picked from the list: "marketing" for a marketing-only account. */
  lead_origin?: string | null;
  /** Picked from the Partnerships list: that account's partner AE and SDR, which a partner deal starts with (never the Sales owners). */
  partner_ae_id?: string | null;
  partner_sdr_id?: string | null;
}

interface Props {
  value: PickedAccount | null;
  onChange: (account: PickedAccount) => void;
  invalid?: boolean;
  /** "all" searches Marketing Inbound's accounts too; the default is the Accounts list. */
  origin?: "all";
  /** Partnerships: offers the accounts Partnerships works, with their partner owners, instead of the Sales list. Defaults to the page's workspace. */
  partner?: boolean;
}

/** A searchable account field for forms. */
export function AccountPicker({ value, onChange, invalid, origin, partner: asked }: Props) {
  // On a Partnerships page it offers Partnerships' accounts unless told otherwise.
  const onPartnerPage = usePageWorkspace() === "partner";
  const partner = asked ?? onPartnerPage;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const term = useDebounced(query.trim(), 200);
  const accounts = useListAccounts(
    { ...(term ? { q: term } : {}), ...(origin ? { origin } : {}), sort: "recent", limit: 8 },
    { query: { enabled: open && !partner, placeholderData: keepPreviousData } },
  );
  const partners = useListPartnerAccounts({ ...(term ? { q: term } : {}), limit: 8 }, { query: { enabled: open && partner, placeholderData: keepPreviousData } });
  const items = partner
    ? (partners.data?.items ?? []).map((row) => ({ id: row.id, name: row.name, domain: row.domain, lead_origin: null, partner_ae_id: row.ae?.id ?? null, partner_sdr_id: row.sdr?.id ?? null }))
    : (accounts.data?.items ?? []);
  const loaded = partner ? partners.data : accounts.data;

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
          {value ? <Avatar name={value.name} shape="square" size="sm" /> : <Building2 aria-hidden className="size-4 text-fg-subtle" />}
          <span className={cn("min-w-0 flex-1 truncate", !value && "text-fg-subtle")}>{value?.name ?? "Pick an account"}</span>
          <ChevronDown aria-hidden className="size-3.5 text-fg-subtle" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[min(22rem,calc(100vw-2rem))] p-2">
        <SearchInput autoFocus value={query} onChange={setQuery} placeholder="Search accounts…" aria-label="Search accounts" />
        <ul className="mt-1 max-h-64 overflow-y-auto">
          {items.map((account) => (
            <li key={account.id}>
              <button
                type="button"
                onClick={() => {
                  onChange({ id: account.id, name: account.name, lead_origin: account.lead_origin, ...(partner ? { partner_ae_id: (account as { partner_ae_id?: string | null }).partner_ae_id, partner_sdr_id: (account as { partner_sdr_id?: string | null }).partner_sdr_id } : {}) });
                  setOpen(false);
                }}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-surface-overlay"
              >
                <Avatar name={account.name} shape="square" size="sm" />
                <span className="min-w-0 flex-1 truncate text-fg">{account.name}</span>
                <span className="truncate text-xs text-fg-subtle">{account.domain}</span>
              </button>
            </li>
          ))}
          {loaded && items.length === 0 ? <li className="px-2 py-3 text-center text-sm text-fg-muted">{partner ? "No Partnerships accounts match" : "No accounts match"}</li> : null}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
