import type { ColumnDef } from "@tanstack/react-table";
import { keepPreviousData, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { IgnoredRow, ListIgnoredSourcedAccountsParams, ListIgnoredSourcedAccountsSort } from "@/shared/api/generated/model";
import { getListIgnoredSourcedAccountsQueryKey, unignoreSourcedAccounts, useListIgnoredSourcedAccounts } from "@/shared/api/generated/sourcing/sourcing";
import { formatDay, formatRelative } from "@/shared/lib/format";
import { Button, DataTable, Dialog, EmptyState, Field, Pagination, SearchInput, Select, Tag, Textarea, Toolbar, toast } from "@/shared/ui";
import { AccountPanel } from "./AccountPanel";
import { reportError } from "./useRefreshSourcing";

const PAGE = 50;
const MOTIONS: Record<string, string> = { M1: "M1 Enterprise", M2: "M2 Mid-market & SMB", M4: "M4 Support automation" };
const REASONS: Record<string, string> = {
  not_a_fit: "Not a fit",
  review_later: "Review later",
  duplicate: "Duplicate",
  agency_low_fit: "Agency, low fit",
  routed_to_partnerships: "Routed to Partnerships",
  other: "Other",
};
// Partner sourcing has these now: they're reviewed there, not un-ignored here.
const WITH_PARTNERSHIPS = "routed_to_partnerships";
type Params = ListIgnoredSourcedAccountsParams;
const COMES_BACK: Record<NonNullable<Params["comes_back"]>, string> = { passed: "Date passed", soon: "Within 30 days", later: "Later", never: "Never" };
const SORTS: Record<ListIgnoredSourcedAccountsSort, string> = { comes_back: "Comes back soonest", recent: "Recently ignored", company: "Company" };

/** Account Research's Ignored view (Annie's card, Rakesh 5 Nov): every ignored or set-aside account across the motions, with Un-ignore. */
export function IgnoredAccounts() {
  const queryClient = useQueryClient();
  const [motion, setMotion] = useState("");
  const [reason, setReason] = useState("");
  const [comesBack, setComesBack] = useState("");
  const [sort, setSort] = useState<ListIgnoredSourcedAccountsSort>("comes_back");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<IgnoredRow[] | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const params: Params = {
    section: "sales",
    motion: (motion || undefined) as Params["motion"],
    reason: (reason || undefined) as Params["reason"],
    comes_back: (comesBack || undefined) as Params["comes_back"],
    q: q || undefined,
    sort,
    limit: PAGE,
    offset,
  };
  const query = useListIgnoredSourcedAccounts(params, { query: { placeholderData: keepPreviousData } });
  const page = query.data;
  const rows = page?.items;
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value);
    setOffset(0);
    setSelected(new Set());
  };

  const restore = async () => {
    if (!restoring) return;
    setBusy(true);
    try {
      const result = await unignoreSourcedAccounts({ ids: restoring.map((row) => row.id), note: note.trim() || undefined });
      toast.success(`${result.changed} back in Account Research for review${result.skipped.length ? `, ${result.skipped.length} skipped` : ""}`);
      setRestoring(null);
      setNote("");
      setSelected(new Set());
      void queryClient.invalidateQueries({ queryKey: getListIgnoredSourcedAccountsQueryKey() });
    } catch (error) {
      reportError(error, "Couldn't un-ignore those");
    } finally {
      setBusy(false);
    }
  };

  const columns: ColumnDef<IgnoredRow, unknown>[] = [
    {
      id: "company",
      header: "Account",
      cell: ({ row: { original: row } }) => (
        <span className="flex max-w-56 flex-col">
          <span className="truncate font-medium">{row.company_name}</span>
          <span className="truncate text-xs text-fg-muted">{row.domain}</span>
        </span>
      ),
    },
    { id: "motion", header: "Motion", cell: ({ row }) => <span className="whitespace-nowrap">{MOTIONS[row.original.motion] ?? row.original.motion}</span> },
    { id: "reason", header: "Reason", cell: ({ row }) => <Tag>{REASONS[row.original.reason] ?? row.original.reason}</Tag> },
    {
      id: "who",
      header: "Ignored by",
      cell: ({ row: { original: row } }) => (
        <span className="flex flex-col whitespace-nowrap text-xs">
          <span>{row.ignored_by?.name ?? "Unknown"}</span>
          <span className="text-fg-muted">{row.ignored_at ? formatRelative(row.ignored_at) : ""}</span>
        </span>
      ),
    },
    { id: "back", header: "Comes back", cell: ({ row }) => <span className="whitespace-nowrap text-fg-muted">{row.original.review_after ? formatDay(row.original.review_after) : "Never"}</span> },
    {
      id: "note",
      header: "Latest note",
      cell: ({ row: { original: row } }) => <span className="line-clamp-2 block max-w-96 min-w-52 whitespace-normal break-words text-xs text-fg-muted">{row.note ?? ""}</span>,
    },
    {
      id: "actions",
      header: "",
      cell: ({ row: { original: row, index } }) =>
        row.reason === WITH_PARTNERSHIPS ? (
          <span className="text-xs whitespace-nowrap text-fg-muted">In Partner sourcing</span>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            data-tour={`ignored-unignore-${index}`}
            onClick={(event) => {
              event.stopPropagation();
              setRestoring([row]);
            }}
          >
            Un-ignore
          </Button>
        ),
    },
  ];

  const counts = page?.counts;
  const chosen = (rows ?? []).filter((row) => selected.has(row.id) && row.reason !== WITH_PARTNERSHIPS);
  return (
    <>
      <Toolbar className="flex-wrap gap-2 px-4 md:px-6" data-tour="ignored-filters">
        <SearchInput value={q} onChange={filter(setQ)} placeholder="Company or domain" aria-label="Search ignored accounts" className="w-full sm:w-56" />
        <Select aria-label="Motion" value={motion} onChange={(event) => filter(setMotion)(event.target.value)} className="w-auto">
          <option value="">All motions</option>
          {Object.entries(MOTIONS).map(([value, label]) => (
            <option key={value} value={value}>
              {label} ({counts?.by_motion[value] ?? 0})
            </option>
          ))}
        </Select>
        <Select aria-label="Reason" value={reason} onChange={(event) => filter(setReason)(event.target.value)} className="w-auto">
          <option value="">All reasons</option>
          {Object.entries(REASONS).map(([value, label]) => (
            <option key={value} value={value}>
              {label} ({counts?.by_reason[value] ?? 0})
            </option>
          ))}
        </Select>
        <Select aria-label="Comes back" value={comesBack} onChange={(event) => filter(setComesBack)(event.target.value)} className="w-auto">
          <option value="">Comes back: any time</option>
          {Object.entries(COMES_BACK).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
        <Select aria-label="Sort" value={sort} onChange={(event) => setSort(event.target.value as ListIgnoredSourcedAccountsSort)} className="w-auto">
          {Object.entries(SORTS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
        {chosen.length ? (
          <Button size="sm" variant="primary" onClick={() => setRestoring(chosen)}>
            Un-ignore {chosen.length}
          </Button>
        ) : null}
      </Toolbar>
      <p className="px-4 pb-2 text-xs text-fg-muted md:px-6">
        {page ? `${page.total} shown of ${counts?.all ?? 0} ignored. Un-ignore puts one back in its motion's queue for a fresh review.` : ""}
      </p>
      <DataTable
        columns={columns}
        rows={rows}
        getRowId={(row) => row.id}
        isLoading={query.isLoading}
        error={query.error}
        onRetry={() => void query.refetch()}
        onRowClick={(row) => setOpen(row.id)}
        selection={{ selected, onChange: setSelected }}
        empty={<EmptyState title="Nothing ignored here" description="Accounts ignored or set aside in Account Research show here, with who did it, when, why and when they come back." />}
      />
      <Pagination total={page?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      <AccountPanel accountId={open} onClose={() => setOpen(null)} />
      {restoring ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !busy && setRestoring(null)}
          title={restoring.length === 1 ? `Un-ignore ${restoring[0].company_name}?` : `Un-ignore ${restoring.length} accounts?`}
          description="Back in its motion's Account Research queue for a fresh review. The account's thread notes who did it and when, and any revisit task for it closes. No new research is started: press Re-research on it if needed."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setRestoring(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} onClick={() => void restore()}>
                Un-ignore
              </Button>
            </>
          }
        >
          <Field label="Why (optional)">
            <Textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} placeholder="Added to the account's thread" />
          </Field>
        </Dialog>
      ) : null}
    </>
  );
}
