import { useQueryClient } from "@tanstack/react-query";
import { Handshake, Plus } from "lucide-react";
import { useState } from "react";

import type { PePartner } from "@/shared/api/generated/model";
import { getListPePartnersQueryKey, useChangePePartner, useListPePartners, useListPeTouches } from "@/shared/api/generated/pe-partners/pe-partners";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDate } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { PartnerDialog, STATUSES } from "./PartnerDialog";
import { TouchDialog } from "./TouchDialog";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "due", label: "Due a touch" },
] as const;

const sinceLine = (row: PePartner) => (row.last_touched_on ? `Last touched ${formatDate(row.last_touched_on)}${row.months_since ? `, ${row.months_since} month${row.months_since === 1 ? "" : "s"} ago` : ""}` : "Never touched");

function Log({ id }: { id: string }) {
  const touches = useListPeTouches(id, { query: { staleTime: 10_000 } });
  if (touches.isLoading) return <Skeleton className="h-10" />;
  const rows = touches.data ?? [];
  return rows.length === 0 ? (
    <p className="text-sm text-fg-muted">No touches logged yet.</p>
  ) : (
    <ul className="flex flex-col gap-1 text-sm text-fg-muted">
      {rows.map((touch) => (
        <li key={touch.id}>
          {formatDate(touch.touched_on)} · {touch.by?.name ?? "Someone"}
          {touch.note ? ` · ${touch.note}` : ""}
        </li>
      ))}
    </ul>
  );
}

/** PE operating partners: who we keep warm at each firm, and a log of the monthly touches. A person adds every row; the CRM sends and reminds nobody. */
export function PePartnersPage() {
  const queryClient = useQueryClient();
  const team = useListTeamMembers({ query: { staleTime: 300_000 } }).data;
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<PePartner | "new" | null>(null);
  const [touching, setTouching] = useState<PePartner | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const partners = useListPePartners({ include_archived: showArchived, ...(filter === "due" ? { due_only: true } : {}) }, { query: { staleTime: 30_000 } });
  const change = useChangePePartner();

  const archive = async (row: PePartner) => {
    try {
      await change.mutateAsync({ partnerId: row.id, data: { archived: !row.archived } });
      toast.success(row.archived ? "Brought back" : "Archived");
      void queryClient.invalidateQueries({ queryKey: getListPePartnersQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Handshake />
          </IconMark>
        }
        title="PE operating partners"
        description="Operating partners at private-equity firms we keep warm, with a log of each monthly touch. A person adds every row; nothing is sent or scheduled from here."
        actions={
          <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
            <Plus /> Add a partner
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} />
          <label className="flex items-center gap-2 text-sm text-fg-muted">
            <input type="checkbox" checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)} /> Show archived
          </label>
        </div>
        {partners.isLoading ? (
          <Skeleton className="h-48" />
        ) : partners.error || !partners.data ? (
          <ErrorState title="Couldn't load the partners" />
        ) : partners.data.length === 0 ? (
          <EmptyState title="Nothing here" description={filter === "due" ? "Nobody is due a touch." : "Add an operating partner to start the list."} />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {partners.data.map((row) => (
              <li key={row.id} className="flex flex-col gap-2 px-4 py-3">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-medium break-words">
                    {row.name}, {row.firm}
                  </span>
                  <Tag color={row.status === "active" ? "green" : "gray"}>{STATUSES.find((s) => s.value === row.status)?.label ?? row.status}</Tag>
                  {row.due ? <Tag color="amber">Due a touch</Tag> : null}
                  {row.archived ? <Tag color="gray">Archived</Tag> : null}
                </span>
                <span className="text-sm text-fg-muted">
                  {row.owner ? `${row.owner.name} owns it` : "Nobody owns it yet"} · {sinceLine(row)} · {row.touches} touch{row.touches === 1 ? "" : "es"}
                  {row.account ? ` · account ${row.account.name}` : ""}
                </span>
                {row.notes ? <span className="rounded-md bg-surface-raised px-3 py-2 text-sm whitespace-pre-wrap break-words">{row.notes}</span> : null}
                <span className="flex flex-wrap gap-2">
                  {!row.archived ? (
                    <Button size="sm" variant="primary" onClick={() => setTouching(row)}>
                      Log a touch
                    </Button>
                  ) : null}
                  <Button size="sm" onClick={() => setEditing(row)}>
                    Change
                  </Button>
                  <Button size="sm" disabled={change.isPending} onClick={() => void archive(row)}>
                    {row.archived ? "Bring back" : "Archive"}
                  </Button>
                  <Button size="sm" onClick={() => setOpen(open === row.id ? null : row.id)}>
                    {open === row.id ? "Hide touches" : "Touches"}
                  </Button>
                </span>
                {open === row.id ? <Log id={row.id} /> : null}
              </li>
            ))}
          </ul>
        )}
      </div>
      {editing ? <PartnerDialog partner={editing === "new" ? undefined : editing} team={team} onClose={() => setEditing(null)} /> : null}
      {touching ? <TouchDialog partnerId={touching.id} partnerName={touching.name} onClose={() => setTouching(null)} /> : null}
    </Page>
  );
}

export default PePartnersPage;
