import type { ColumnDef } from "@tanstack/react-table";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Badge, DataTable, EmptyState, Pagination, Person } from "@/shared/ui";

const PAGE = 25;

const columns: ColumnDef<ProspectListItem, unknown>[] = [
  {
    id: "name",
    header: "Prospect",
    cell: ({ row: { original: p } }) => (
      <div className="min-w-44">
        <div className="font-medium text-fg">{p.name}</div>
        <div className="truncate text-xs text-fg-muted">{p.title ?? "No title"}</div>
      </div>
    ),
  },
  {
    id: "contact",
    header: "Contact",
    cell: ({ row: { original: p } }) => (
      <div className="text-xs text-fg-muted">
        <div className="truncate">{p.email ?? "No email"}</div>
        <div>{p.phone ?? ""}</div>
      </div>
    ),
  },
  {
    id: "persona",
    header: "Persona",
    cell: ({ row: { original: p } }) => (p.persona ? <Badge tone="accent">{humanize(p.persona)}</Badge> : "—"),
  },
  {
    id: "status",
    header: "Last outcome",
    cell: ({ row: { original: p } }) => (p.call_disposition ? <Badge>{humanize(p.call_disposition)}</Badge> : "—"),
  },
  { id: "sdr", header: "SDR", cell: ({ row: { original: p } }) => <Person name={p.sdr?.name} /> },
  {
    id: "touch",
    header: "Last touch",
    cell: ({ row: { original: p } }) => <span className="text-fg-muted">{formatRelative(p.last_touch_at)}</span>,
  },
];

export function AccountProspects({ accountId }: { accountId: string }) {
  const navigate = useNavigate();
  const [offset, setOffset] = useState(0);
  const prospects = useListProspects(
    { account_id: accountId, limit: PAGE, offset },
    { query: { placeholderData: (previous) => previous } },
  );
  return (
    <div>
      <DataTable
        columns={columns}
        rows={prospects.data?.items}
        getRowId={(p) => p.id}
        isLoading={prospects.isLoading}
        error={prospects.error}
        onRetry={() => void prospects.refetch()}
        onRowClick={(p) => navigate(`/contacts/${p.id}`)}
        skeletonRows={4}
        empty={<EmptyState title="No prospects at this account yet" description="Find people here, or add them in the classic view." />}
      />
      <Pagination total={prospects.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
    </div>
  );
}
