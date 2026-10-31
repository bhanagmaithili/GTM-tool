import type { ColumnDef } from "@tanstack/react-table";
import { Link } from "react-router-dom";

import type { AccountListItem, AccountOptions, TeamMember } from "@/shared/api/generated/model";
import type { ColumnOption } from "@/shared/lib/columns";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Avatar, Tag, Tooltip } from "@/shared/ui";
import { ChannelCell } from "@/features/marketing/ChannelCell";
import { OwnerCell, StatusCell } from "./AccountCells";
import { INTENT_LABELS, dispositionColor, intentColor, labelFor, tierColor } from "./labels";

export interface ColumnContext {
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  /** May change the owners shown: admins, and the marketing role in Marketing Inbound. */
  canAssign: boolean;
  /** The Marketing Inbound list: a shared account shows its marketing AE and SDR. */
  marketing: boolean;
  canEdit: (account: AccountListItem) => boolean;
  onStatus: (account: AccountListItem) => void;
  /** Query string to come back to this list from a record. */
  from: string;
  /** "LinkedIn Ads · Big Book Campaign" for a stored channel. */
  channelLabel: (value: string | null | undefined) => string;
}

/** Every column a person can show, in the default order. Ids that sort match the sort keys. */
export const ACCOUNT_COLUMNS: ColumnOption[] = [
  { id: "name_asc", label: "Account", locked: true },
  { id: "icp_desc", label: "ICP fit" },
  { id: "channel", label: "Channel" },
  { id: "intent", label: "Intent" },
  { id: "status", label: "Status" },
  { id: "ae", label: "AE" },
  { id: "sdr", label: "SDR" },
  { id: "prospects", label: "Prospects" },
  { id: "touched", label: "Last touch" },
  { id: "disposition", label: "Disposition" },
  { id: "signals", label: "Signals" },
  { id: "industry", label: "Industry" },
  { id: "employees", label: "Employees" },
  { id: "funding", label: "Funding", defaultHidden: true },
  { id: "hq", label: "Headquarters" },
  { id: "recent", label: "Added" },
];

const muted = (value: string | null | undefined) => (value ? <span className="block max-w-44 truncate text-fg-muted">{value}</span> : <span className="text-fg-subtle">—</span>);

export function accountColumns(ctx: ColumnContext): ColumnDef<AccountListItem, unknown>[] {
  return [
    {
      id: "name_asc",
      header: "Account",
      enableSorting: true,
      meta: { sticky: true, className: "min-w-64" },
      cell: ({ row: { original: a } }) => (
        <Link to={`/accounts/${a.id}`} state={{ from: ctx.from }} className="flex min-w-0 items-center gap-2.5 py-1">
          <Avatar name={a.name} shape="square" />
          <span className="min-w-0">
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-medium text-fg hover:underline">{a.name}</span>
              {ctx.marketing && a.shared ? (
                <Tooltip content="Also in Accounts, where its sourcing AE and SDR work it. The owners here are its marketing AE and SDR.">
                  <Tag color="blue">In Accounts</Tag>
                </Tooltip>
              ) : null}
            </span>
            <span className="block truncate text-xs text-fg-subtle">{a.domain_unresolved ? <span className="text-warning">No real domain yet</span> : a.domain}</span>
          </span>
        </Link>
      ),
    },
    {
      id: "icp_desc",
      header: "ICP fit",
      enableSorting: true,
      cell: ({ row: { original: a } }) =>
        a.icp_score === null ? (
          <span className="text-fg-subtle">Unscored</span>
        ) : (
          <Tag color={tierColor(a.icp_tier)}>
            {labelFor(ctx.options?.tiers, a.icp_tier) ?? "Scored"} · {a.icp_score}
          </Tag>
        ),
    },
    {
      id: "channel",
      header: "Channel",
      meta: { className: "max-w-56" },
      cell: ({ row: { original: a } }) => <ChannelCell label={ctx.channelLabel(a.marketing_channel)} />,
    },
    {
      id: "intent",
      header: "Intent",
      enableSorting: true,
      cell: ({ row: { original: a } }) =>
        a.intent || a.journey_stage ? (
          <Tooltip content="Recotap's read of their buying intent, and where they are in the journey">
            <span className="flex flex-col items-start gap-0.5">
              {a.intent ? (
                <Tag color={intentColor(a.intent)}>
                  {INTENT_LABELS[a.intent]} · {a.intent_score}
                </Tag>
              ) : null}
              {a.journey_stage ? <span className="text-xs text-fg-muted">{a.journey_stage}</span> : null}
            </span>
          </Tooltip>
        ) : (
          <span className="text-fg-subtle">—</span>
        ),
    },
    {
      id: "status",
      header: "Status",
      cell: ({ row: { original: a } }) => (
        <span className="flex flex-col items-start gap-1">
          <StatusCell status={a.account_status} options={ctx.options} onEdit={ctx.canEdit(a) ? () => ctx.onStatus(a) : undefined} />
          {a.held_for_rep_data ? <Tag color="amber">held - waiting for rep data</Tag> : null}
        </span>
      ),
    },
    {
      id: "ae",
      header: "AE",
      meta: { className: "min-w-36" },
      cell: ({ row: { original: a } }) => <OwnerCell accountId={a.id} role="ae" person={a.owner} team={ctx.team} canAssign={ctx.canAssign} marketing={ctx.marketing && a.shared} compact />,
    },
    {
      id: "sdr",
      header: "SDR",
      meta: { className: "min-w-36" },
      cell: ({ row: { original: a } }) => <OwnerCell accountId={a.id} role="sdr" person={a.sdr} team={ctx.team} canAssign={ctx.canAssign} marketing={ctx.marketing && a.shared} compact />,
    },
    {
      id: "prospects",
      header: "Prospects",
      meta: { className: "text-right tabular-nums" },
      cell: ({ row: { original: a } }) => (a.prospect_count ? formatNumber(a.prospect_count) : <span className="text-fg-subtle">0</span>),
    },
    {
      id: "touched",
      header: "Last touch",
      enableSorting: true,
      cell: ({ row: { original: a } }) =>
        a.last_touch_at ? (
          <span className="whitespace-nowrap text-fg-muted">{formatRelative(a.last_touch_at)}</span>
        ) : (
          <span className="whitespace-nowrap text-warning">Never</span>
        ),
    },
    {
      id: "disposition",
      header: "Disposition",
      cell: ({ row: { original: a } }) =>
        a.disposition ? <Tag color={dispositionColor(a.disposition)}>{labelFor(ctx.options?.dispositions, a.disposition)}</Tag> : <span className="text-fg-subtle">—</span>,
    },
    {
      id: "signals",
      header: "Signals",
      cell: ({ row: { original: a } }) => {
        const tags = [...(a.lead_origin === "marketing" ? ["Marketing"] : []), ...(a.priority_tag ? [a.priority_tag] : []), ...a.events];
        if (!tags.length) return <span className="text-fg-subtle">—</span>;
        const shown = tags.slice(0, 2);
        return (
          <Tooltip content={tags.join(" · ")}>
            <span className="flex max-w-52 items-center gap-1">
              {shown.map((tag) => (
                <Tag key={tag} color={tag === "Marketing" ? "green" : "purple"}>
                  {tag}
                </Tag>
              ))}
              {tags.length > shown.length ? <span className="text-xs text-fg-subtle">+{tags.length - shown.length}</span> : null}
            </span>
          </Tooltip>
        );
      },
    },
    { id: "industry", header: "Industry", cell: ({ row: { original: a } }) => muted(a.industry) },
    {
      id: "employees",
      header: "Employees",
      meta: { className: "text-right tabular-nums" },
      cell: ({ row: { original: a } }) =>
        a.employee_count === null ? <span className="text-fg-subtle">—</span> : <span className="text-fg-muted">{formatNumber(a.employee_count)}</span>,
    },
    { id: "funding", header: "Funding", cell: ({ row: { original: a } }) => muted(a.funding_stage) },
    { id: "hq", header: "Headquarters", cell: ({ row: { original: a } }) => muted(a.headquarters) },
    {
      id: "recent",
      header: "Added",
      enableSorting: true,
      cell: ({ row: { original: a } }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(a.created_at)}</span>,
    },
  ];
}
