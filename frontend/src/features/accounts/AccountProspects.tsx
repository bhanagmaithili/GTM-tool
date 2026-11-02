import { keepPreviousData } from "@tanstack/react-query";
import { ListPlus } from "lucide-react";
import { useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { canAssignProspect, canEditProspect } from "@/features/prospects/access";
import { ProspectBulkBar } from "@/features/prospects/ProspectBulkBar";
import { prospectColumns } from "@/features/prospects/prospectColumns";
import { ProspectStatusDialog } from "@/features/prospects/ProspectStatusDialog";
import { useProspectSelection } from "@/features/prospects/useProspectSelection";
import type { ProspectListItem } from "@/shared/api/generated/model";
import { useGetProspectOptions, useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatNumber } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { useMe } from "@/shared/session/me";
import { Button, DataTable, EmptyState, Pagination, SearchInput } from "@/shared/ui";

const PAGE = 25;
const FIVE_MINUTES = 5 * 60_000;
// The columns that matter on an account: who they are, where they stand, how to reach them.
const SHOWN = ["name_asc", "status", "persona", "call", "phone", "email", "local_time", "sdr", "touched"];

interface Props {
  account: { id: string; name: string };
  /** Adds everyone here to a sequence together; absent when the viewer can't edit the account. */
  onSequence?: () => void;
}

/** Everyone at the account, including role mailboxes the main list hides: pick some to sequence or assign. */
export function AccountProspects({ account, onSequence }: Props) {
  const navigate = useNavigate();
  const location = useLocation();
  const now = useNow();
  const { data: me } = useMe();
  const [offset, setOffset] = useState(0);
  const [q, setQ] = useState("");
  const [search, onSearch] = useSearchDraft(q, (value) => {
    setQ(value);
    setOffset(0);
  });
  const [statusFor, setStatusFor] = useState<ProspectListItem | null>(null);
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const filters = useMemo(() => ({ account_id: account.id, ...(q ? { q } : {}) }), [account.id, q]);
  const prospects = useListProspects({ ...filters, limit: PAGE, offset }, { query: { placeholderData: keepPreviousData } });
  const total = prospects.data?.total ?? 0;
  const selection = useProspectSelection(prospects.data?.items, total, filters);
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
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          {total || q ? <SearchInput value={search} onChange={onSearch} placeholder="Search name, title, email…" className="w-full sm:w-72" aria-label="Search people" /> : null}
          <p className="text-sm text-fg-muted">
            {prospects.data ? `${formatNumber(prospects.data.total)} ${prospects.data.total === 1 ? "person" : "people"} ${q ? "match" : `at ${account.name}`}` : " "}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {/* It always means everyone here, so it steps aside while a search narrows the list. */}
          {onSequence && total && !q ? (
            <Button size="sm" onClick={onSequence}>
              <ListPlus /> Add everyone to a sequence
            </Button>
          ) : null}
        </div>
      </div>
      {selection.canSelectAll || selection.isAll ? (
        <p className="text-sm text-fg-muted">
          {selection.isAll ? `All ${formatNumber(total)} people here are selected. ` : `All ${prospects.data?.items.length} on this page are selected. `}
          <button type="button" className="font-medium text-accent hover:underline" onClick={selection.isAll ? selection.clear : selection.selectAll}>
            {selection.isAll ? "Clear selection" : `Select all ${formatNumber(total)}`}
          </button>
        </p>
      ) : null}
      <div className="overflow-hidden rounded-lg border border-line">
        <DataTable
          columns={columns}
          rows={prospects.data?.items}
          getRowId={(p) => p.id}
          isLoading={prospects.isLoading}
          error={prospects.error}
          onRetry={() => void prospects.refetch()}
          onRowClick={(p) => navigate(`/prospects/${p.id}`, { state: back })}
          selection={selection.tableSelection}
          skeletonRows={4}
          empty={
            q ? (
              <EmptyState title="Nobody here matches" description="Try part of a name or job title." />
            ) : (
              <EmptyState title="No prospects at this account yet" description="Prospecting 1 finds the right people when an account joins the backlog." />
            )
          }
        />
        <Pagination total={total} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      </div>
      <ProspectBulkBar selection={selection} options={options} team={team} me={me} />
      {statusFor ? <ProspectStatusDialog prospect={statusFor} options={options?.statuses} open onOpenChange={(open) => !open && setStatusFor(null)} /> : null}
    </div>
  );
}
