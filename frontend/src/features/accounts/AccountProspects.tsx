import { keepPreviousData } from "@tanstack/react-query";
import { UserSearch } from "lucide-react";
import { useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { canAssignProspect, canEditProspect, canFindPeople } from "@/features/prospects/access";
import { FindPeopleSheet } from "@/features/prospects/FindPeopleSheet";
import { prospectColumns } from "@/features/prospects/prospectColumns";
import { ProspectStatusDialog } from "@/features/prospects/ProspectStatusDialog";
import type { ProspectListItem } from "@/shared/api/generated/model";
import { useGetProspectOptions, useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatNumber } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Button, DataTable, EmptyState, Pagination } from "@/shared/ui";

const PAGE = 25;
const FIVE_MINUTES = 5 * 60_000;
// The columns that matter on an account: who they are, where they stand, how to reach them.
const SHOWN = ["name_asc", "status", "persona", "call", "phone", "email", "local_time", "sdr", "touched"];

/** Everyone at the account, including role mailboxes the main list hides, with a way to find more. */
export function AccountProspects({ account }: { account: { id: string; name: string } }) {
  const navigate = useNavigate();
  const location = useLocation();
  const now = useNow();
  const { data: me } = useMe();
  const [offset, setOffset] = useState(0);
  const [statusFor, setStatusFor] = useState<ProspectListItem | null>(null);
  const [finding, setFinding] = useState(false);
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const prospects = useListProspects({ account_id: account.id, limit: PAGE, offset }, { query: { placeholderData: keepPreviousData } });
  const back = useMemo(() => ({ backTo: `${location.pathname}?tab=prospects`, backLabel: account.name }), [account.name, location.pathname]);

  const columns = useMemo(
    () =>
      prospectColumns({
        options,
        team,
        canEdit: (p) => canEditProspect(me, p),
        canAssign: (p) => canAssignProspect(me, p),
        onStatus: setStatusFor,
        accountHref: (id) => `/accounts/${id}`,
        linkState: back,
        now,
      }).filter((column) => column.id && SHOWN.includes(column.id)),
    [back, me, now, options, team],
  );

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-muted">
          {prospects.data ? `${formatNumber(prospects.data.total)} ${prospects.data.total === 1 ? "person" : "people"} at ${account.name}` : " "}
        </p>
        {canFindPeople(me) ? (
          <Button size="sm" variant="primary" onClick={() => setFinding(true)}>
            <UserSearch /> Find people
          </Button>
        ) : null}
      </div>
      <div className="overflow-hidden rounded-lg border border-line">
        <DataTable
          columns={columns}
          rows={prospects.data?.items}
          getRowId={(p) => p.id}
          isLoading={prospects.isLoading}
          error={prospects.error}
          onRetry={() => void prospects.refetch()}
          onRowClick={(p) => navigate(`/prospects/${p.id}`, { state: back })}
          skeletonRows={4}
          empty={
            <EmptyState
              title="No prospects at this account yet"
              description="Find the right people here: search by title or seniority, then add the ones worth working."
              action={canFindPeople(me) ? <Button onClick={() => setFinding(true)}>Find people</Button> : undefined}
            />
          }
        />
        <Pagination total={prospects.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      </div>
      {statusFor ? <ProspectStatusDialog prospect={statusFor} options={options?.statuses} open onOpenChange={(open) => !open && setStatusFor(null)} /> : null}
      {finding ? <FindPeopleSheet open onOpenChange={setFinding} account={account} /> : null}
    </div>
  );
}
