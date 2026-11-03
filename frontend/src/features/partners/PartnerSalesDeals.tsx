import { X } from "lucide-react";
import { useState } from "react";

import { useLinkSalesDeal, useSalesDealOptions, useUnlinkSalesDeal } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerAccountRecord, SalesDealLinkRole } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardHeader, SearchInput, Select, toast } from "@/shared/ui";

const ROLES: { value: SalesDealLinkRole; label: string }[] = [
  { value: "sourced", label: "Sourced" },
  { value: "influenced", label: "Influenced" },
  { value: "co_sell", label: "Co-sell" },
];
const roleLabel = (role: string) => ROLES.find((item) => item.value === role)?.label ?? role;

/** The sales deals this partner brought in or helped with (spec 46.4). Sales sees only "Partner: <name>" on them. */
export function PartnerSalesDeals({ account, onSaved }: { account: PartnerAccountRecord; onSaved: (next: PartnerAccountRecord) => void }) {
  const [query, setQuery] = useState("");
  const [role, setRole] = useState<SalesDealLinkRole>("sourced");
  const found = useSalesDealOptions({ q: query.trim() }, { query: { enabled: query.trim().length >= 2 } });
  const link = useLinkSalesDeal();
  const unlink = useUnlinkSalesDeal();
  const failed = (error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't save that");

  return (
    <Card data-tour="partner-sales-deals">
      <CardHeader title="Sales deals it brought" />
      <div className="flex flex-col gap-2 p-4">
        {account.sourced_sales_deals.length ? (
          account.sourced_sales_deals.map((deal) => (
            <div key={deal.id} className="flex items-center justify-between gap-2 text-sm">
              <span className="min-w-0 truncate">
                <span className="text-fg">{deal.name}</span>
                <span className="text-fg-muted"> · {deal.stage_label} · {roleLabel(deal.role)}</span>
              </span>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`Take ${account.name} off ${deal.name}`}
                onClick={() => unlink.mutate({ companyId: account.id, dealId: deal.id }, { onSuccess: onSaved, onError: failed })}
              >
                <X className="size-3.5" />
              </Button>
            </div>
          ))
        ) : (
          <p className="text-sm text-fg-muted">None yet. Name this partner on a sales deal it sourced, influenced or co-sold.</p>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <SearchInput value={query} onChange={setQuery} placeholder="Find a sales deal" aria-label="Find a sales deal" className="min-w-48 flex-1" />
          <Select aria-label="Its part in the deal" value={role} onChange={(event) => setRole(event.target.value as SalesDealLinkRole)}>
            {ROLES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
        </div>
        {query.trim().length >= 2 ? (
          <ul className="flex flex-col gap-1">
            {(found.data ?? []).map((deal) => (
              <li key={deal.id} className="flex items-center justify-between gap-2 text-sm">
                <span className="min-w-0 truncate">
                  {deal.name}
                  <span className="text-fg-muted">{deal.partner ? ` · named on ${deal.partner}` : ""}</span>
                </span>
                <Button
                  size="sm"
                  onClick={() =>
                    link.mutate(
                      { companyId: account.id, data: { deal_id: deal.id, role } },
                      { onSuccess: (next) => { onSaved(next); setQuery(""); }, onError: failed }, // prettier-ignore
                    )
                  }
                >
                  Name {account.name}
                </Button>
              </li>
            ))}
            {found.data && !found.data.length ? <li className="text-sm text-fg-muted">No sales deal matches.</li> : null}
          </ul>
        ) : null}
      </div>
    </Card>
  );
}
