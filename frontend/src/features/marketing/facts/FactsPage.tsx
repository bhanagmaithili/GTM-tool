import { ClipboardCheck, Plus, Upload } from "lucide-react";
import { useState } from "react";

import { useListClientFacts } from "@/shared/api/generated/client-facts/client-facts";
import { formatDate } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag } from "@/shared/ui";
import { FactDetail } from "./FactDetail";
import { kindLabel, STATUS } from "./facts";
import { ImportFactsDialog } from "./ImportFactsDialog";
import { NewFactDialog } from "./NewFactDialog";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "approved", label: "Approved" },
  { value: "draft", label: "Waiting" },
  { value: "retired", label: "Retired" },
] as const;

/** The numbers and claims about each customer that content may use: each with its source, approved by someone other than its author. Nothing is sent from here. */
export function FactsPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const facts = useListClientFacts(filter === "all" ? {} : { status: filter }, { query: { staleTime: 60_000 } });

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ClipboardCheck />
          </IconMark>
        }
        title="Approved facts"
        description="The numbers and claims about each customer, with where they came from. Only an approved fact that hasn't expired can go into content."
        actions={
          <>
            <Button size="sm" onClick={() => setImporting(true)}>
              <Upload /> Import a CSV
            </Button>
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add a fact
            </Button>
          </>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {facts.isLoading ? (
          <Skeleton className="h-48" />
        ) : facts.error || !facts.data ? (
          <ErrorState title="Couldn't load the facts" />
        ) : facts.data.length === 0 ? (
          <EmptyState title="No facts yet" description="Add a number or claim about a customer, with its source. Someone else approves it before it can be used." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line-subtle bg-surface">
            {facts.data.map((item) => {
              const status = STATUS[item.status] ?? { label: item.status, color: "gray" as const };
              return (
                <li key={item.id}>
                  <button type="button" onClick={() => setOpen(item.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{item.customer}</span>
                      <Tag color="gray">{kindLabel(item.kind)}</Tag>
                      {item.named ? null : <Tag color="blue">Anonymised</Tag>}
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm">{item.claim}</span>
                    <span className="text-sm text-fg-muted">
                      {item.value ?? "No figure yet"}
                      {item.expires_on ? ` · ends ${formatDate(item.expires_on)}` : ""}
                      {item.source_url ? " · source on file" : " · no source yet"}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? (
        <NewFactDialog
          onClose={() => setAdding(false)}
          onMade={(id) => {
            setAdding(false);
            setOpen(id);
          }}
        />
      ) : null}
      {importing ? <ImportFactsDialog onClose={() => setImporting(false)} /> : null}
      {open ? <FactDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default FactsPage;
