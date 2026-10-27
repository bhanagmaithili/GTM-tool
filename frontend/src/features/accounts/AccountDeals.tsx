import { keepPreviousData } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { DealsTable } from "@/features/deals/DealsTable";
import { NewDealDialog } from "@/features/deals/NewDealDialog";
import type { DealSort } from "@/features/deals/useDealListState";
import { useGetDealOptions, useListDeals } from "@/shared/api/generated/deals/deals";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatNumber } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState } from "@/shared/ui";

const FIVE_MINUTES = 5 * 60_000;

/** Every live deal on the account, open and closed, with a way to start the next one. */
export function AccountDeals({ account }: { account: { id: string; name: string } }) {
  const navigate = useNavigate();
  const location = useLocation();
  const now = useNow();
  const { data: me } = useMe();
  const [sort, setSort] = useState<DealSort>("stage");
  const [creating, setCreating] = useState(false);
  const { data: options } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const deals = useListDeals({ account_id: account.id }, { query: { placeholderData: keepPreviousData } });
  const back = { backTo: `${location.pathname}?tab=deals`, backLabel: account.name };
  const count = deals.data?.items.length ?? 0;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-muted">{deals.data ? `${formatNumber(count)} deal${count === 1 ? "" : "s"} at ${account.name}` : " "}</p>
        {me && !me.impersonated_by ? (
          <Button size="sm" variant="primary" onClick={() => setCreating(true)}>
            <Plus /> New deal
          </Button>
        ) : null}
      </div>
      <div className="overflow-hidden rounded-lg border border-line">
        <DealsTable
          deals={deals.data?.items}
          options={options}
          sort={sort}
          onSort={setSort}
          now={now}
          isLoading={deals.isLoading}
          error={deals.error}
          onRetry={() => void deals.refetch()}
          onOpen={(deal) => navigate(`/deals/${deal.id}`, { state: back })}
          empty={<EmptyState title="No deals at this account yet" description="Start one when a meeting is booked." action={<Button onClick={() => setCreating(true)}>New deal</Button>} />}
        />
      </div>
      {creating ? <NewDealDialog open onOpenChange={setCreating} options={options} team={team} me={me} account={account} /> : null}
    </div>
  );
}
