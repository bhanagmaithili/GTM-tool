import type { ColumnDef } from "@tanstack/react-table";
import type { ReactNode } from "react";

import type { QueueRow } from "@/shared/api/generated/model";
import { Badge, Tag } from "@/shared/ui";
import { LinkedText } from "./LinkedText";
import { tierColor, verdictTone } from "./runLabels";

const NONE = <span className="text-fg-subtle">—</span>;

function text(value: string | null | undefined, width = "max-w-48"): ReactNode {
  return value ? <span className={`block truncate ${width}`} title={value}>{value}</span> : NONE;
}

function score(value: number | null | undefined): ReactNode {
  return value === null || value === undefined ? NONE : <span className="tabular-nums">{value}/10</span>;
}

/** Careers from research: how many PS or support roles are open, and the top links. Its shape comes from Studio. */
function careers(value: QueueRow["careers"]): ReactNode {
  if (!value) return NONE;
  const open = value.open_roles ?? value.open_ps_roles ?? value.count;
  const links = Array.isArray(value.links) ? value.links.slice(0, 3) : Array.isArray(value.top_links) ? value.top_links.slice(0, 3) : [];
  return (
    <span className="flex max-w-56 flex-col">
      {open !== undefined && open !== null ? <span className="tabular-nums">{String(open)} open</span> : null}
      {links.map((link: unknown, index: number) => (
        <LinkedText key={index} text={String(link)} className="truncate" />
      ))}
    </span>
  );
}

export const QUEUE_COLUMNS: ColumnDef<QueueRow, unknown>[] = [
  {
    id: "company",
    header: "Company",
    meta: { sticky: true, className: "min-w-52" },
    cell: ({ row }) => (
      <div className="min-w-0">
        <span className="block truncate font-medium text-fg">{row.original.company_name}</span>
        <span className="mt-0.5 flex flex-wrap gap-1 empty:hidden">
          {row.original.status === "resubmitted" ? <Badge tone="info">Resubmitted</Badge> : null}
          {row.original.status === "rework_requested" ? <Badge tone="neutral">With Studio</Badge> : null}
          {row.original.comments ? <Tag className="tabular-nums">{row.original.comments} {row.original.comments === 1 ? "comment" : "comments"}</Tag> : null}
          {row.original.is_test ? <Tag color="purple">Test</Tag> : null}
          {row.original.returning ? <Tag color="teal">Returning</Tag> : null}
          {row.original.possible_duplicate ? <Badge tone="warning">Possible duplicate</Badge> : null}
        </span>
      </div>
    ),
  },
  {
    id: "website",
    header: "Website",
    cell: ({ row }) => (
      <a href={`https://${row.original.domain}`} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
        {row.original.domain}
      </a>
    ),
  },
  { id: "tier", header: "Tier", cell: ({ row }) => (row.original.tier ? <Tag color={tierColor(row.original.tier)}>{row.original.tier}</Tag> : NONE) },
  { id: "verdict", header: "Verdict", cell: ({ row }) => (row.original.verdict ? <Badge tone={verdictTone(row.original.verdict)}>{row.original.verdict}</Badge> : NONE) },
  { id: "icp_fit", header: "ICP fit", cell: ({ row }) => score(row.original.icp_fit) },
  { id: "intent", header: "Intent", cell: ({ row }) => score(row.original.intent) },
  { id: "confidence", header: "Confidence", cell: ({ row }) => text(row.original.confidence) },
  {
    id: "source",
    header: "Source",
    cell: ({ row }) => (
      <span className="flex max-w-48 flex-col">
        {row.original.source_id ? <span className="truncate" title={row.original.source_id}>{row.original.source_id}</span> : NONE}
        {row.original.source_url ? <LinkedText text={row.original.source_url} className="truncate" /> : null}
      </span>
    ),
  },
  { id: "hq", header: "HQ / region", cell: ({ row }) => text(row.original.hq) },
  { id: "category", header: "Category", cell: ({ row }) => text(row.original.category) },
  { id: "fit_type", header: "Fit type", cell: ({ row }) => text(row.original.fit_type) },
  { id: "money", header: "Money band", cell: ({ row }) => text(row.original.money) },
  { id: "employees", header: "PS team / employees", cell: ({ row }) => text(row.original.employees) },
  { id: "route", header: "Route", cell: ({ row }) => text(row.original.route ?? row.original.motion) },
  { id: "lead_package", header: "Lead package", cell: ({ row }) => text(row.original.lead_package) },
  { id: "personas", header: "Top personas", cell: ({ row }) => text(row.original.personas.slice(0, 3).join(", ") || null, "max-w-56") },
  {
    id: "signals",
    header: "Key signals",
    cell: ({ row }) =>
      row.original.key_signals.length ? (
        <span className="flex max-w-64 flex-col">
          {row.original.key_signals.slice(0, 3).map((signal, index) => (
            <LinkedText key={index} text={signal} className="truncate" />
          ))}
        </span>
      ) : (
        NONE
      ),
  },
  { id: "careers", header: "Careers", cell: ({ row }) => careers(row.original.careers) },
  { id: "reason", header: "Reason", cell: ({ row }) => text(row.original.reason, "max-w-72") },
];
