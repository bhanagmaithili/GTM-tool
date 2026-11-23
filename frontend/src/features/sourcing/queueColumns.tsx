import type { ColumnDef } from "@tanstack/react-table";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

import type { QueueRow } from "@/shared/api/generated/model";
import type { ColumnOption } from "@/shared/lib/columns";
import { Badge, Tag, Tooltip } from "@/shared/ui";
import { moneyLine, negativeLabel, ownershipLine, revenueLine, scoreColor } from "./evidence";
import { PossibleDuplicate } from "./PossibleDuplicate";
import { RequalifyTag } from "./RequalifyTag";
import { LinkedText } from "./LinkedText";
import { QueueRowActions, type IgnoreChoice, type ReviewAction } from "./QueueRowActions";
import { tierColor, verdictTone } from "./runLabels";

const NONE = <span className="text-fg-subtle">—</span>;

function text(value: string | null | undefined, width = "max-w-48"): ReactNode {
  return value ? <span className={`block truncate ${width}`} title={value}>{value}</span> : NONE;
}

/** The reader needs the whole line: "Below M1 bar · Revenue $46.6m" says nothing with its figure cut off. */
function wrapped(value: string | null | undefined): ReactNode {
  return value ? <span className="block max-w-52 whitespace-normal">{value}</span> : NONE;
}

function score(value: number | null | undefined): ReactNode {
  return value === null || value === undefined ? NONE : <Tag color={scoreColor(value)} className="tabular-nums">{value}/10</Tag>;
}

interface Context {
  openId: string | null;
  onToggle: (id: string) => void;
  onAction: (action: ReviewAction, id: string) => void;
  onIgnore: (id: string, reason: IgnoreChoice) => void;
  onRoute?: (id: string) => void;
}

/** Every column a reviewer can show. The spec's row comes first; the rest are off until someone adds them. */
export const QUEUE_COLUMN_OPTIONS: ColumnOption[] = [
  { id: "company", label: "Company", locked: true },
  { id: "motion", label: "Motion" },
  { id: "verdict", label: "Verdict" },
  { id: "tier", label: "Tier" },
  { id: "fit_type", label: "Fit type" },
  { id: "icp_fit", label: "ICP fit" },
  { id: "intent", label: "Intent" },
  { id: "confidence", label: "Confidence" },
  { id: "money", label: "Money band" },
  { id: "revenue", label: "Best revenue" },
  { id: "ownership", label: "Ownership / last round" },
  { id: "region", label: "Region" },
  { id: "category", label: "Category" },
  { id: "negative", label: "Negative signals" },
  { id: "source", label: "Source" },
  { id: "actions", label: "Actions" },
  { id: "hq", label: "HQ", defaultHidden: true },
  { id: "core_sor", label: "Core system of record", defaultHidden: true },
  { id: "funding", label: "Total funding", defaultHidden: true },
  { id: "employees", label: "Employees", defaultHidden: true },
  { id: "ps_team", label: "PS team", defaultHidden: true },
  { id: "cycle", label: "Implementation cycle", defaultHidden: true },
  { id: "ps_hiring", label: "PS hiring", defaultHidden: true },
  { id: "careers", label: "Open roles", defaultHidden: true },
  { id: "lead_package", label: "Lead package", defaultHidden: true },
  { id: "personas", label: "Target titles", defaultHidden: true },
  { id: "reason", label: "Reason", defaultHidden: true },
  { id: "icp_why", label: "ICP why", defaultHidden: true },
  { id: "intent_why", label: "Intent why", defaultHidden: true },
];

export function queueColumns({ openId, onToggle, onAction, onIgnore, onRoute }: Context): ColumnDef<QueueRow, unknown>[] {
  return [
    {
      id: "company",
      header: "Company",
      meta: { sticky: true, className: "min-w-44 md:min-w-60" },
      cell: ({ row: { original: row, index } }) => (
        <div className="flex min-w-0 items-start gap-1.5">
          <button type="button" data-tour={`research-row-${index}`} aria-label={openId === row.id ? "Hide details" : "More details"} aria-expanded={openId === row.id} className="mt-0.5 rounded-sm text-fg-muted hover:text-fg" onClick={() => onToggle(row.id)}>
            {openId === row.id ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />}
          </button>
          <div className="min-w-0">
            <a href={`https://${row.domain}`} target="_blank" rel="noreferrer noopener" className="inline-flex max-w-full items-center gap-1 font-medium text-fg hover:underline" title={row.domain}>
              <span className="truncate">{row.company_name}</span> <ExternalLink aria-hidden className="size-3 shrink-0 text-fg-subtle" />
            </a>
            <span className="mt-0.5 flex flex-wrap gap-1 empty:hidden">
              {row.status === "resubmitted" ? <Badge tone="info">Resubmitted</Badge> : null}
              {row.status === "agency_review" ? <Badge tone="warning">{row.channel === "event" ? (row.source_label ?? "Event") : "Agency review"}</Badge> : null}
              {row.status === "pending_review" && row.channel === "event" ? <Badge tone="warning">{row.source_label ?? "Event"}</Badge> : null}
              {row.channel === "import" && (row.status === "pending_review" || row.status === "agency_review") ? <Badge tone="info">Imported</Badge> : null}
              {row.status === "rework_requested" ? <Badge tone="neutral">With Studio</Badge> : null}
              {row.comments ? <Tag className="tabular-nums">{row.comments} {row.comments === 1 ? "comment" : "comments"}</Tag> : null}
              {row.is_test ? <Tag color="purple">Test</Tag> : null}
              {row.returning ? <Tag color="teal">Returning</Tag> : null}
              <RequalifyTag tag={row.requalify} />
              {row.possible_duplicate ? <PossibleDuplicate row={row} /> : null}
            </span>
          </div>
        </div>
      ),
    },
    { id: "motion", header: "Motion", cell: ({ row }) => row.original.motion },
    { id: "verdict", header: "Verdict", cell: ({ row }) => (row.original.verdict ? <Badge tone={verdictTone(row.original.verdict)}>{row.original.verdict}</Badge> : NONE) },
    { id: "tier", header: "Tier", cell: ({ row }) => (row.original.tier ? <Tag color={tierColor(row.original.tier)}>{row.original.tier}</Tag> : NONE) },
    { id: "fit_type", header: "Fit type", cell: ({ row }) => text(row.original.fit_type, "max-w-40") },
    { id: "icp_fit", header: "ICP fit", cell: ({ row }) => score(row.original.icp_fit) },
    { id: "intent", header: "Intent", cell: ({ row }) => score(row.original.intent) },
    { id: "confidence", header: "Confidence", cell: ({ row }) => text(row.original.confidence) },
    { id: "money", header: "Money band", cell: ({ row }) => wrapped(moneyLine(row.original)) },
    {
      id: "revenue",
      header: "Best revenue",
      cell: ({ row }) => (
        <span className="flex flex-col items-start gap-0.5">
          {text(revenueLine(row.original), "max-w-52")}
          {row.original.revenue_disagrees ? (
            <Tooltip content="Two sources put revenue more than 25% apart. Read the evidence before trusting the band.">
              <span>
                <Tag color="amber">Sources disagree</Tag>
              </span>
            </Tooltip>
          ) : null}
        </span>
      ),
    },
    { id: "ownership", header: "Ownership / last round", cell: ({ row }) => text(ownershipLine(row.original), "max-w-52") },
    { id: "region", header: "Region", cell: ({ row }) => text(row.original.region, "max-w-36") },
    { id: "category", header: "Category", cell: ({ row }) => text(row.original.category, "max-w-40") },
    {
      id: "negative",
      header: "Negative",
      cell: ({ row: { original: row } }) =>
        row.negative_signal_count ? (
          <Tooltip content={row.negative_signal_types.map(negativeLabel).join(", ")}>
            <span>
              <Tag color="pink" dot className="tabular-nums">
                {row.negative_signal_count}
              </Tag>
            </span>
          </Tooltip>
        ) : (
          NONE
        ),
    },
    {
      id: "source",
      header: "Source",
      cell: ({ row }) => (
        <span className="flex max-w-40 flex-col">
          {row.original.source_id ? <span className="truncate" title={row.original.source_id}>{row.original.source_label ?? row.original.source_id}</span> : NONE}
          {row.original.source_url ? <LinkedText text={row.original.source_url} className="truncate" /> : null}
        </span>
      ),
    },
    { id: "actions", header: "Actions", meta: { stickyEnd: true }, cell: ({ row }) => <QueueRowActions row={row.original} onAction={onAction} onIgnore={onIgnore} onRoute={onRoute} /> },
    { id: "hq", header: "HQ", cell: ({ row }) => text(row.original.hq) },
    { id: "core_sor", header: "Core system of record", cell: ({ row }) => text(row.original.core_sor, "max-w-56") },
    { id: "funding", header: "Total funding", cell: ({ row }) => (row.original.funding_total_usd !== null ? <span className="tabular-nums">${new Intl.NumberFormat(undefined, { notation: "compact" }).format(row.original.funding_total_usd)}</span> : NONE) },
    { id: "employees", header: "Employees", cell: ({ row }) => text(row.original.employees_best) },
    { id: "ps_team", header: "PS team", cell: ({ row }) => text(row.original.ps_team) },
    { id: "cycle", header: "Implementation cycle", cell: ({ row }) => (row.original.impl_cycle_max_months !== null ? <span className="tabular-nums">Up to {row.original.impl_cycle_max_months} months</span> : NONE) },
    { id: "ps_hiring", header: "PS hiring", cell: ({ row }) => (row.original.has_ps_hiring ? <Tag color="green">Hiring</Tag> : NONE) },
    { id: "careers", header: "Open roles", cell: ({ row }) => (row.original.open_roles !== null ? <span className="tabular-nums">{row.original.open_roles}</span> : NONE) },
    { id: "lead_package", header: "Lead package", cell: ({ row }) => text(row.original.lead_package) },
    { id: "personas", header: "Target titles", cell: ({ row }) => text(row.original.personas.slice(0, 3).join(", ") || null, "max-w-56") },
    { id: "reason", header: "Reason", cell: ({ row }) => text(row.original.reason, "max-w-72") },
    { id: "icp_why", header: "ICP why", cell: ({ row }) => text(row.original.icp_why, "max-w-72") },
    { id: "intent_why", header: "Intent why", cell: ({ row }) => text(row.original.intent_why, "max-w-72") },
  ];
}
