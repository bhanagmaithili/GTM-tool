import { keepPreviousData } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Download, Handshake } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { exportPartnerAccounts, useListPartnerAccounts, usePartnerTeam } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { ExportPartnerAccountsParams, ListPartnerAccountsParams, PartnerAccountRow } from "@/shared/api/generated/model";
import { ASSIGNED_OPTIONS } from "@/features/accounts/assigned";
import { AssignedCell } from "@/features/accounts/AssignedCell";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { useCan } from "@/shared/session/me";
import { Button, DataTable, EmptyState, IconMark, MultiSelect, Page, PageHeader, Pagination, Segmented, SelectChip, Tag, Toolbar, toast } from "@/shared/ui";
import { PartnerAccountsActions } from "./PartnerAccountsActions";
import { PartnerBulkBar } from "./PartnerBulkBar";
import { PartnerSearch } from "./PartnerSearch";
import { PartnerTagBar } from "./PartnerTagBar";
import { usePartnerExtras } from "./usePartnerExtras";
import { TAG_LABELS, usePartnerTags, type PartnerTagField } from "./usePartnerTags";

const LIMIT = 50;
type Filters = Record<PartnerTagField | "ae" | "sdr" | "status", string[]>;
// The list leaves out Not a fit and Do not contact until one of them is asked for.
const STATUS_OPTIONS = [
  { value: "active", label: "Active" },
  { value: "not_a_fit", label: "Not a fit" },
  { value: "dnd", label: "Do not contact" },
];
/** A filter with nothing picked isn't sent at all. */
const some = (values: string[]) => (values.length ? values : undefined);
const NONE: Filters = { partner_type: [], platforms: [], tier: [], motion: [], source: [], ae: [], sdr: [], status: [] };

const tags = (values: string[]) =>
  values.length ? (
    <span className="flex flex-wrap gap-1">
      {values.map((value) => (
        <Tag key={value}>{value}</Tag>
      ))}
    </span>
  ) : (
    <span className="text-fg-subtle">None</span>
  );

const columns: ColumnDef<PartnerAccountRow, unknown>[] = [
  {
    id: "name",
    header: "Account",
    cell: ({ row }) => (
      <span className="flex flex-col">
        <span className="font-medium text-fg">{row.original.name}</span>
        <span className="text-xs text-fg-muted">{row.original.domain}</span>
      </span>
    ),
  },
  { id: "ae", header: "Partner AE", cell: ({ row }) => row.original.ae?.name ?? <span className="text-fg-subtle">No owner</span> },
  { id: "sdr", header: "Partner SDR", cell: ({ row }) => row.original.sdr?.name ?? <span className="text-fg-subtle">No SDR</span> },
  { id: "assigned", header: "Assigned", cell: ({ row }) => <AssignedCell at={row.original.assigned_at} owned={Boolean(row.original.ae || row.original.sdr)} /> },
  { id: "partner_types", header: "Partner type", cell: ({ row }) => tags(row.original.partner_types) },
  { id: "tier", header: "Tier", cell: ({ row }) => row.original.tier ?? "—" },
  { id: "motion", header: "Motion", cell: ({ row }) => row.original.motion ?? "—" },
  { id: "platforms", header: "Platforms", cell: ({ row }) => tags(row.original.platforms) },
  { id: "status", header: "Status", cell: ({ row }) => row.original.status ?? "—" },
  { id: "deals", header: "Partner deals", cell: ({ row }) => <span className="tabular-nums">{row.original.partner_deals}</span> },
  { id: "touched", header: "Last touch", cell: ({ row }) => (row.original.last_touch_at ? formatRelative(row.original.last_touch_at) : "Never") },
];

/** Partnerships > Accounts (spec 46.4): the companies the partnerships team works, every tag filterable (46.4a). */
export function PartnerAccountsPage() {
  const navigate = useNavigate();
  const options = usePartnerTags();
  const { data: team } = usePartnerTeam();
  // My day's "Accounts with no campaign" card links here with these two (10 Nov 2026).
  const [search, setSearch] = useSearchParams();
  const noCampaign = search.get("no_campaign") === "1";
  const mine = search.get("mine") === "1";
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<Filters>(NONE);
  const [sort, setSort] = useState<"name" | "last_touch" | "assigned">("name");
  const [assigned, setAssigned] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const extras = usePartnerExtras(() => setOffset(0));
  const canExport = useCan("export_data");
  const [exporting, setExporting] = useState(false);
  // What the list is filtered by: the export asks for the same, whatever page is showing.
  const filtered: ExportPartnerAccountsParams = {
    q: query.trim() || undefined,
    ...extras.params(query),
    partner_type: some(filters.partner_type),
    platform: some(filters.platforms),
    tier: some(filters.tier),
    motion: some(filters.motion),
    source: some(filters.source),
    ae: some(filters.ae),
    sdr: some(filters.sdr),
    status: some(filters.status),
    ...(assigned ? { assigned_within: Number(assigned) as ListPartnerAccountsParams["assigned_within"] } : {}),
    ...(noCampaign ? { no_campaign: true } : {}),
    ...(mine ? { mine: true } : {}),
    sort,
  };
  const params: ListPartnerAccountsParams = { ...filtered, limit: LIMIT, offset };
  const list = useListPartnerAccounts(params, { query: { placeholderData: keepPreviousData } });
  const people = useMemo(() => (team ?? []).map((person) => ({ value: person.id, label: person.name })), [team]);
  const set = (key: keyof Filters) => (value: string[]) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setOffset(0);
  };

  const exportAll = async () => {
    setExporting(true);
    try {
      // The server checked "Export lists" and logged the export when it made the file.
      downloadBlob(datedFilename("partner-accounts"), new Blob([await exportPartnerAccounts(filtered)], { type: "text/csv;charset=utf-8" }));
    } catch {
      toast.error("Couldn't export the list. Try again in a moment.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <Page>
      <PageHeader
        title="Accounts"
        eyebrow="Partnerships"
        icon={
          <IconMark>
            <Handshake className="size-4" />
          </IconMark>
        }
        meta={list.data ? formatNumber(list.data.total) : undefined}
        description="The partners the partnerships team works. A company Sales works too says so on its record."
        actions={
          <>
            {canExport ? (
              <Button size="sm" variant="secondary" loading={exporting} disabled={!list.data?.total} onClick={() => void exportAll()}>
                <Download /> Export
              </Button>
            ) : null}
            <PartnerAccountsActions team={team ?? []} />
          </>
        }
      />
      {noCampaign ? (
        <p className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
          Showing {mine ? "your " : ""}accounts with no campaign yet, none parked or on a live deal.
          <button type="button" className="text-accent hover:underline" onClick={() => setSearch({}, { replace: true })}>
            Show all
          </button>
        </p>
      ) : null}
      <Toolbar className="flex-wrap" data-tour="partner-account-filters">
        <PartnerSearch value={query} onChange={(next) => { setQuery(next); setOffset(0); }} broad={extras.broad} onBroad={extras.setBroad} /> {/* prettier-ignore */}
        {(Object.keys(TAG_LABELS) as PartnerTagField[]).map((field) => (
          <MultiSelect key={field} label={TAG_LABELS[field]} options={options[field]} value={filters[field]} onChange={set(field)} />
        ))}
        <MultiSelect label="Partner AE" options={people} value={filters.ae} onChange={set("ae")} />
        <MultiSelect label="Partner SDR" options={people} value={filters.sdr} onChange={set("sdr")} />
        <MultiSelect label="Status" options={STATUS_OPTIONS} value={filters.status} onChange={set("status")} />
        <SelectChip label="Assigned" options={ASSIGNED_OPTIONS} value={assigned} onChange={(next) => { setAssigned(next); setOffset(0); }} />
        {extras.controls}
        <Segmented
          label="Sort"
          value={sort}
          onChange={setSort}
          options={[
            { value: "name", label: "A to Z" },
            { value: "last_touch", label: "Last touch" },
            { value: "assigned", label: "Recently assigned" },
          ]}
        />
      </Toolbar>
      <PartnerBulkBar ids={[...selected]} team={team ?? []} onClear={() => setSelected(new Set())} />
      <PartnerTagBar ids={[...selected]} />
      <div data-tour="partner-accounts-list" className="contents">
      <DataTable
        selection={{ selected, onChange: setSelected }}
        columns={columns}
        rows={list.data?.items}
        getRowId={(row) => row.id}
        isLoading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        onRowClick={(row) => navigate(`/partners/accounts/${row.id}`)}
        empty={<EmptyState title="No partner accounts here" description="Approved partner sourcing rows and partner deals bring their companies here." />}
      />
      </div>
      {list.data ? <Pagination total={list.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} /> : null}
    </Page>
  );
}

export default PartnerAccountsPage;
