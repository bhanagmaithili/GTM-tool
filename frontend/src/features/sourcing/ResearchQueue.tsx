import { keepPreviousData } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useGetSourcingQueueFacets, useListSourcingQueue } from "@/shared/api/generated/sourcing/sourcing";
import type { ListSourcingQueueSection, ListSourcingQueueSort, MotionOverview, QueueRow } from "@/shared/api/generated/model";
import { DataTable, EmptyState, Pagination, SearchInput, Select, Switch, Toolbar } from "@/shared/ui";
import { AccountPanel } from "./AccountPanel";
import { QUEUE_COLUMNS } from "./queueColumns";
import { queueFiltersFrom } from "./queueFilters";

const PAGE = 50;
const SORTS: { value: ListSourcingQueueSort; label: string }[] = [
  { value: "default", label: "Tier, then ICP fit" },
  { value: "icp_fit", label: "ICP fit" },
  { value: "intent", label: "Intent" },
  { value: "company", label: "Company" },
  { value: "newest", label: "Newest" },
];
const INTENTS = [9, 8, 7, 6, 5, 3];

function Filter({ label, value, options, onChange }: { label: string; value: string; options: { value: string; label: string }[]; onChange: (value: string) => void }) {
  return (
    <Select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)} className="w-auto max-w-44">
      <option value="">{label}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  );
}

const asOptions = (values: (string | number)[] | undefined) => (values ?? []).map((value) => ({ value: String(value), label: String(value) }));

/** One motion's accounts waiting for review. */
export function ResearchQueue({ section, motion }: { section: ListSourcingQueueSection; motion: MotionOverview["motion"] }) {
  const [params, setParams] = useSearchParams();
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const filters = queueFiltersFrom(params);
  const filterKey = JSON.stringify(filters);
  useEffect(() => setOffset(0), [filterKey, motion]);
  const query = useListSourcingQueue({ section, motion, limit: PAGE, offset, ...filters }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  const facets = useGetSourcingQueueFacets({ section, motion, show_test: filters.show_test });
  const set = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  return (
    <>
      <Toolbar>
        <SearchInput value={params.get("q") ?? ""} onChange={(value) => set("q", value)} placeholder="Company or domain" aria-label="Search this queue" className="w-full sm:w-56" />
        <Filter label="Verdict" value={params.get("verdict") ?? ""} options={asOptions(facets.data?.verdicts)} onChange={(value) => set("verdict", value)} />
        <Filter label="Tier" value={params.get("tier") ?? ""} options={asOptions(facets.data?.tiers)} onChange={(value) => set("tier", value)} />
        <Filter label="Fit" value={params.get("fit") ?? ""} options={asOptions(facets.data?.fit_types)} onChange={(value) => set("fit", value)} />
        <Filter label="Intent" value={params.get("intent") ?? ""} options={INTENTS.map((value) => ({ value: String(value), label: `${value}+` }))} onChange={(value) => set("intent", value)} />
        <Filter label="Source" value={params.get("source") ?? ""} options={asOptions(facets.data?.sources)} onChange={(value) => set("source", value)} />
        <Filter label="Round" value={params.get("round") ?? ""} options={asOptions(facets.data?.rounds)} onChange={(value) => set("round", value)} />
        <Select aria-label="Sort" value={params.get("sort") ?? "default"} onChange={(event) => set("sort", event.target.value === "default" ? null : event.target.value)} className="w-auto max-w-44">
          {SORTS.map((sort) => (
            <option key={sort.value} value={sort.value}>
              {sort.label}
            </option>
          ))}
        </Select>
        <span className="flex items-center gap-2 text-xs text-fg-muted sm:ml-auto">
          <Switch checked={filters.show_test === true} label="Show test runs" onChange={(on) => set("test", on ? "1" : null)} />
          Show test runs
        </span>
      </Toolbar>
      <div className="min-h-0 flex-1 overflow-auto">
        <DataTable<QueueRow>
          columns={QUEUE_COLUMNS}
          rows={query.data?.items}
          getRowId={(row) => row.id}
          isLoading={query.isLoading}
          error={query.error}
          onRetry={() => query.refetch()}
          onRowClick={(row) => setOpen(row.id)}
          empty={<EmptyState title="Nothing waiting for review" description="Accounts appear here when a research run finishes." />}
        />
      </div>
      <Pagination total={query.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      <AccountPanel accountId={open} onClose={() => setOpen(null)} />
    </>
  );
}
