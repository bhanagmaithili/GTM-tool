import { Plus, Scale, Upload } from "lucide-react";
import { useState } from "react";

import { formatDate } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag } from "@/shared/ui";
import { ClaimDetail } from "./ClaimDetail";
import { useClaims } from "./claimsApi";
import { STATUS } from "./claims";
import { ImportClaimsDialog } from "./ImportClaimsDialog";
import { NewClaimDialog } from "./NewClaimDialog";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "approved", label: "Approved" },
  { value: "draft", label: "Waiting" },
  { value: "retired", label: "Retired" },
] as const;

/** The statements we may print about competitors, each with its source and an end date, approved by the product reviewer or an admin. Nothing is sent from here. */
export function ClaimsPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const claims = useClaims(filter === "all" ? undefined : filter);

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Scale />
          </IconMark>
        }
        title="Competitor claims"
        description="What we may say about a competitor, with where it was seen. Only an approved claim that hasn't expired can go into content, and a comparison page can't be approved while one of its claims is waiting or expired."
        actions={
          <>
            <Button size="sm" onClick={() => setImporting(true)}>
              <Upload /> Import a CSV
            </Button>
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add a claim
            </Button>
          </>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {claims.isLoading ? (
          <Skeleton className="h-48" />
        ) : claims.error || !claims.data ? (
          <ErrorState title="Couldn't load the claims" />
        ) : claims.data.length === 0 ? (
          <EmptyState title="No claims yet" description="Add a statement about a competitor with its source. The product reviewer or an admin approves it before it can be used." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line-subtle bg-surface">
            {claims.data.map((item) => {
              const status = STATUS[item.status] ?? { label: item.status, color: "gray" as const };
              return (
                <li key={item.id}>
                  <button type="button" onClick={() => setOpen(item.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{item.competitor}</span>
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm">{item.claim}</span>
                    <span className="text-sm text-fg-muted">
                      Ends {formatDate(item.expires_on)}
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
        <NewClaimDialog
          onClose={() => setAdding(false)}
          onMade={(id) => {
            setAdding(false);
            setOpen(id);
          }}
        />
      ) : null}
      {importing ? <ImportClaimsDialog onClose={() => setImporting(false)} /> : null}
      {open ? <ClaimDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default ClaimsPage;
