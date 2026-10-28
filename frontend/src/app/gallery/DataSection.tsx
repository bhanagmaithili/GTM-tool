import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { useMemo, useState } from "react";

import { resolveColumns, type ColumnLayout } from "@/shared/lib/columns";
import { Button, ColumnChooser, DataTable, EmptyState, MultiSelect, Pagination, Person, Segmented, SelectChip, SortableList, SortMenu, Tag, Toolbar } from "@/shared/ui";
import { PROSPECTS, STAGES, type GalleryProspect } from "./fixtures";
import { Row, Section, Stage } from "./parts";

const COLUMNS: ColumnDef<GalleryProspect, unknown>[] = [
  {
    id: "name",
    header: "Name",
    enableSorting: true,
    meta: { sticky: true, className: "min-w-52" },
    cell: ({ row }) => (
      <div className="min-w-0">
        <div className="truncate font-medium text-fg">{row.original.name}</div>
        <div className="truncate text-xs text-fg-muted">{row.original.title}</div>
      </div>
    ),
  },
  { id: "company", header: "Account", enableSorting: true, accessorKey: "company", meta: { className: "min-w-36" } },
  {
    id: "status",
    header: "Status",
    enableSorting: false,
    cell: ({ row }) => (
      <Tag color={row.original.status.color} dot>
        {row.original.status.label}
      </Tag>
    ),
  },
  { id: "owner", header: "SDR", enableSorting: false, cell: ({ row }) => <Person name={row.original.owner} />, meta: { className: "min-w-40" } },
  { id: "calls", header: "Calls", enableSorting: false, accessorKey: "calls", meta: { className: "text-right tabular-nums" } },
  { id: "touched", header: "Last touch", enableSorting: true, accessorKey: "touched", meta: { className: "whitespace-nowrap text-fg-muted" } },
];

const CHOOSABLE = [
  { id: "name", label: "Name", locked: true },
  { id: "company", label: "Account" },
  { id: "status", label: "Status" },
  { id: "owner", label: "SDR" },
  { id: "calls", label: "Calls", defaultHidden: true },
];

const SORTS = [
  { value: "recent", label: "Recently added" },
  { value: "touched", label: "Last touched" },
  { value: "name", label: "Name A–Z" },
] as const;

type TableState = "rows" | "loading" | "empty" | "error";

export function DataSection() {
  const [state, setState] = useState<TableState>("rows");
  const [replay, setReplay] = useState(0);
  const [sorting, setSorting] = useState<SortingState>([{ id: "name", desc: false }]);
  const [selected, setSelected] = useState<Set<string>>(new Set(["2"]));
  const [layout, setLayout] = useState<ColumnLayout | null>(null);
  const [sort, setSort] = useState<(typeof SORTS)[number]["value"]>("recent");
  const [stages, setStages] = useState<string[]>(["demo", "proposal"]);
  const [owner, setOwner] = useState("anyone");
  const [offset, setOffset] = useState(0);
  const [steps, setSteps] = useState(["Intro email", "Call", "LinkedIn connect", "Follow-up email"]);
  const columns = useMemo(() => resolveColumns(CHOOSABLE, layout), [layout]);

  return (
    <Section
      id="data"
      title="Tables and filters"
      description="40px rows, a sticky header and a sticky name column. Rows fade in once on first paint, never on a refetch."
    >
      <Row label="Data table" hint="sort · select · states" className="flex-col items-stretch">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented
            label="Table state"
            options={[
              { value: "rows", label: "Rows" },
              { value: "loading", label: "Loading" },
              { value: "empty", label: "Empty" },
              { value: "error", label: "Error" },
            ]}
            value={state}
            onChange={setState}
          />
          <Button size="sm" variant="ghost" onClick={() => setReplay((count) => count + 1)}>
            Replay first paint
          </Button>
        </div>
        <Stage className="flex h-80 flex-col">
          <Toolbar className="px-3 md:px-3">
            <MultiSelect label="Stage" options={STAGES} value={stages} onChange={setStages} />
            <SelectChip
              label="Owner"
              options={[
                { value: "anyone", label: "Anyone" },
                { value: "me", label: "Me" },
                { value: "none", label: "Unassigned" },
              ]}
              value={owner}
              onChange={setOwner}
            />
            <div className="ml-auto flex items-center gap-1">
              <ColumnChooser columns={columns} onChange={setLayout} />
              <SortMenu options={[...SORTS]} value={sort} onChange={setSort} />
            </div>
          </Toolbar>
          <DataTable
            key={replay}
            className="flex-1"
            columns={COLUMNS}
            rows={state === "rows" ? PROSPECTS : state === "empty" ? [] : undefined}
            getRowId={(row) => row.id}
            isLoading={state === "loading"}
            error={state === "error" ? new Error("down") : undefined}
            onRetry={() => setState("rows")}
            sorting={sorting}
            onSortingChange={setSorting}
            onRowClick={() => undefined}
            selection={{ selected, onChange: setSelected }}
            skeletonRows={6}
            empty={<EmptyState title="No prospects match these filters" description="Try removing a filter." action={<Button size="sm">Clear filters</Button>} />}
          />
          <Pagination total={128} limit={50} offset={offset} onOffsetChange={setOffset} />
        </Stage>
      </Row>
      <Row label="Sortable list" hint="drag the handle, or space + arrows">
        <Stage className="max-w-sm p-2">
          <SortableList
            items={steps}
            id={(step) => step}
            onReorder={setSteps}
            render={(step, index) => (
              <div className="flex h-8 items-center gap-2 text-sm">
                <span className="w-4 text-xs text-fg-subtle tabular-nums">{index + 1}</span>
                {step}
              </div>
            )}
          />
        </Stage>
      </Row>
    </Section>
  );
}
