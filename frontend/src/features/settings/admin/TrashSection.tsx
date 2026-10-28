import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Handshake } from "lucide-react";
import { useState } from "react";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { isApiError } from "@/shared/api/http";
import { deletedAccounts, deletedDeals, restoreAccount, restoreDeal, type DeletedAccount, type DeletedDeal } from "@/shared/api/legacyAdmin";
import { formatDay, formatMoney } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, SearchInput, Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { DeletedProspects } from "./DeletedProspects";

const matches = (text: string, query: string) =>
  query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => text.toLowerCase().includes(word));

/** Deleted accounts and deals, newest first, each one click (and a check) from coming back; and who deleted which prospect. */
export function TrashSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const accounts = useQuery({ queryKey: ["settings-trash-accounts"], queryFn: deletedAccounts });
  const deals = useQuery({ queryKey: ["settings-trash-deals"], queryFn: deletedDeals });
  const options = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  if (accounts.isLoading || deals.isLoading) return <Skeleton className="h-96" />;
  if (accounts.error || deals.error) return <ErrorState title="Couldn't open the Trash" />;
  const stageLabel = (stage: string | null) => options.data?.stages.find((s) => s.id === stage)?.label ?? stage ?? "No stage";
  const trashedAccounts = new Set((accounts.data ?? []).map((account) => account.name));
  const shownAccounts = (accounts.data ?? []).filter((account) => matches(`${account.name} ${account.domain ?? ""}`, query));
  const shownDeals = (deals.data ?? []).filter((deal) => matches(`${deal.name} ${deal.company_name ?? ""}`, query));

  const refresh = async () => {
    await queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith("settings-trash") });
    // Restored records reappear everywhere they're listed.
    await queryClient.invalidateQueries({ predicate: (q) => /\/api\/v2\/(accounts|deals|prospects)/.test(String(q.queryKey[0])) });
  };
  const bringBack = async (id: string, work: () => Promise<string>) => {
    setBusy(id);
    try {
      toast.success(await work());
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't restore it");
    } finally {
      setBusy(null);
    }
  };
  const onAccount = (account: DeletedAccount) => {
    const what = account.merged_into_name
      ? `Restore ${account.name}? It was merged into ${account.merged_into_name}; restoring brings it back as its own account, with its deals.`
      : `Restore ${account.name}? It comes back with its ${account.prospect_count} prospects and the deals deleted with it.`;
    if (!window.confirm(what)) return;
    void bringBack(account.id, async () => {
      const result = await restoreAccount(account.id);
      return `${result.name} restored${result.deals_restored ? ` with ${result.deals_restored} deal${result.deals_restored === 1 ? "" : "s"}` : ""}`;
    });
  };
  const onDeal = (deal: DeletedDeal) => {
    const orphan = deal.company_name && trashedAccounts.has(deal.company_name);
    const what = orphan
      ? `${deal.company_name} is in the Trash too, so this deal would stay hidden. Restoring the account brings its deals back with it. Restore just the deal anyway?`
      : `Restore ${deal.name}? It goes back on the board in ${stageLabel(deal.stage)}. Tasks closed when it was deleted stay closed.`;
    if (!window.confirm(what)) return;
    void bringBack(deal.id, async () => `${(await restoreDeal(deal.id)).name} restored${orphan ? ": restore its account to see it" : ""}`);
  };

  return (
    <div className="flex flex-col gap-4">
      <SearchInput value={query} onChange={setQuery} placeholder="Find a deleted account, deal or prospect" aria-label="Find in Trash" className="sm:w-80" />
      <SettingsCard
        title="Deleted accounts"
        icon={<Building2 aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag>{accounts.data?.length ?? 0}</Tag>}
        description="Restoring an account brings back its prospects and the deals deleted with it."
      >
        {!shownAccounts.length ? (
          <EmptyState title={query ? "No deleted account matches" : "No deleted accounts"} />
        ) : (
          shownAccounts.map((account) => (
            <div key={account.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-fg">{account.name}</p>
                <p className="truncate text-xs text-fg-muted">
                  {[account.domain, `${account.prospect_count} prospects`, account.merged_into_name ? `merged into ${account.merged_into_name}` : null].filter(Boolean).join(" · ")}
                </p>
              </div>
              <span className="text-xs text-fg-muted">{account.deleted_at ? `Deleted ${formatDay(account.deleted_at.slice(0, 10))}` : null}</span>
              <Button size="sm" variant="secondary" disabled={busy === account.id} onClick={() => onAccount(account)}>
                Restore
              </Button>
            </div>
          ))
        )}
      </SettingsCard>
      <SettingsCard
        title="Deleted deals"
        icon={<Handshake aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag>{deals.data?.length ?? 0}</Tag>}
        description="Deals deleted on their own. A deal whose account is also deleted comes back with the account."
      >
        {!shownDeals.length ? (
          <EmptyState title={query ? "No deleted deal matches" : "No deleted deals"} />
        ) : (
          shownDeals.map((deal) => (
            <div key={deal.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-fg">{deal.name}</p>
                <p className="truncate text-xs text-fg-muted">
                  {[deal.company_name, stageLabel(deal.stage), deal.amount ? formatMoney(deal.amount) : null].filter(Boolean).join(" · ")}
                </p>
              </div>
              {deal.company_name && trashedAccounts.has(deal.company_name) ? <Tag color="amber">Account deleted too</Tag> : null}
              <span className="text-xs text-fg-muted">{deal.deleted_at ? `Deleted ${formatDay(deal.deleted_at.slice(0, 10))}` : null}</span>
              <Button size="sm" variant="secondary" disabled={busy === deal.id} onClick={() => onDeal(deal)}>
                Restore
              </Button>
            </div>
          ))
        )}
      </SettingsCard>
      <DeletedProspects query={query} />
      <p className="text-xs text-fg-muted">The newest 200 of each are shown. Deleted prospects, meetings and tasks can&apos;t be restored from here.</p>
    </div>
  );
}
