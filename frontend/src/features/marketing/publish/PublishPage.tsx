import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import { whenText } from "./whenText";
import { EmptyState, ErrorState, Field, Page, PageHeader, Select, Skeleton, Tag } from "@/shared/ui";
import { PublishDrawer } from "./PublishDrawer";
import { type Destination, type PublishRow, usePublishRows } from "./publishApi";

const NAMES = { framer: "Framer", linkedin: "LinkedIn", brevo: "Brevo", youtube: "YouTube", chat: "Internal chat space", other: "Other (manual)" } as const;
const STATE = { ready: ["Ready to publish", "blue"], staged: ["Draft staged", "amber"], posted: ["Posted", "green"] } as const;

/** Publish (Phase 1, M-2.11): approved pieces by destination. Open to Raghav and the people an admin names, for channels on the new flow only; the old Review and send stays as it is. Nothing here posts, sends or schedules. */
export default function PublishPage({ embedded = false }: { embedded?: boolean }) {
  const [destination, setDestination] = useState<Destination | "">("");
  const [open, setOpen] = useState<PublishRow | null>(null);
  const rows = usePublishRows(destination);
  const list = rows.data?.rows ?? [];
  const Frame = embedded ? Fragment : Page;
  return (
    <Frame>
      {embedded ? null : <PageHeader title="Publish" description="Approved pieces by destination. Framer is a draft a person publishes; LinkedIn is posted by hand; Brevo is a draft. Nothing is posted or sent from here." />}
      <div className="flex flex-col gap-3 p-4 md:px-6">
        <Field label="Destination" className="max-w-xs">
          <Select value={destination} onChange={(event) => setDestination(event.target.value as Destination | "")}>
            <option value="">All destinations</option>
            {(Object.keys(NAMES) as Destination[]).map((d) => <option key={d} value={d}>{NAMES[d]}</option>)}
          </Select>
        </Field>
        {rows.isLoading ? <Skeleton className="h-24 w-full" /> : null}
        {rows.isError ? <ErrorState title="Publish isn't open to you yet" description="Ask an admin to turn the new Publish flow on for your channels." /> : null}
        {!rows.isLoading && !rows.isError && list.length === 0 ? <EmptyState title="Nothing to publish" description="Approved pieces of channels on the new flow show here." /> : null}
        <ul className="flex flex-col gap-2">
          {list.map((row) => (
            <li key={row.piece_id}>
              {embedded ? (
                <Link to={`/marketing/pieces/${row.piece_id}`} className="flex w-full flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3 text-left hover:bg-surface-muted">
                <span className="font-medium">{row.title}{row.is_test ? <Tag color="gray" className="ml-2">Test</Tag> : null}</span>
                <span className="flex items-center gap-2 text-sm text-fg-muted">
                  {NAMES[row.destination]}
                  {row.publish_date ? <span>{whenText(row.publish_date)}</span> : null}
                  <Tag color={(STATE[row.state] ?? [row.state, "gray"])[1]}>{(STATE[row.state] ?? [row.state, "gray"])[0]}</Tag>
                </span>
              </Link>
              ) : (
                <button type="button" className="flex w-full flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3 text-left hover:bg-surface-muted" onClick={() => setOpen(row)}>
                <span className="font-medium">{row.title}{row.is_test ? <Tag color="gray" className="ml-2">Test</Tag> : null}</span>
                <span className="flex items-center gap-2 text-sm text-fg-muted">
                  {NAMES[row.destination]}
                  {row.publish_date ? <span>{whenText(row.publish_date)}</span> : null}
                  <Tag color={(STATE[row.state] ?? [row.state, "gray"])[1]}>{(STATE[row.state] ?? [row.state, "gray"])[0]}</Tag>
                </span>
              </button>
              )}
            </li>
          ))}
        </ul>
      </div>
      {!embedded && open ? <PublishDrawer row={list.find((r) => r.piece_id === open.piece_id) ?? open} onClose={() => setOpen(null)} /> : null}
    </Frame>
  );
}
