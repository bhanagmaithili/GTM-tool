import type { ColumnDef } from "@tanstack/react-table";
import { Link } from "react-router-dom";

import { ChannelCell } from "@/features/marketing/ChannelCell";
import type { AccountListItem, AccountOptions, TeamMember } from "@/shared/api/generated/model";
import type { ColumnOption } from "@/shared/lib/columns";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Avatar, Tag, Tooltip } from "@/shared/ui";
import { FitTag, IntentCell, PeopleCell, StatusCell, TeamCell } from "./AccountCells";
import { AssignedCell } from "./AssignedCell";
import { OutreachCell } from "./OutreachCell";
import { outreachOf, outreachWord } from "./outreach";
import { dispositionColor, labelFor } from "./labels";
import type { AccountsPersona } from "./persona";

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

/** Every column a person can show. Few by default: working the account, not facts about the company. Ids that sort match the sort keys. */
export const ACCOUNT_COLUMNS: ColumnOption[] = [
  { id: "name_asc", label: "Account", locked: true },
  { id: "channel", label: "Channel", defaultHidden: true },
  { id: "intent", label: "Intent" },
  { id: "status", label: "Status" },
  { id: "motion", label: "Motion", defaultHidden: true },
  { id: "team", label: "Team" },
  { id: "assigned", label: "Assigned" },
  { id: "prospects", label: "People" },
  { id: "outreach", label: "Outreach" },
  { id: "touched", label: "Last touch", defaultHidden: true },
  { id: "recent", label: "Added", defaultHidden: true },
  { id: "icp_desc", label: "Fit", defaultHidden: true },
  { id: "signals", label: "Signals", defaultHidden: true },
  { id: "industry", label: "Industry", defaultHidden: true },
  { id: "employees", label: "Employees", defaultHidden: true },
  { id: "hq", label: "Headquarters", defaultHidden: true },
  { id: "funding", label: "Funding", defaultHidden: true },
  { id: "disposition", label: "Disposition", defaultHidden: true },
  { id: "lane", label: "Lane", defaultHidden: true },
];

/** The same columns, with what this persona sees before choosing anything. */
export function columnsForPersona(persona: AccountsPersona): ColumnOption[] {
  const shown = new Set(persona === "marketing" ? ["channel", "recent"] : persona === "ops" ? ["recent"] : []);
  return ACCOUNT_COLUMNS.map((column) => (shown.has(column.id) ? { ...column, defaultHidden: false } : column));
}

const DESK = { className: "max-md:hidden" };

/** Marketing-sourced: a marketing-only account, a sales account marketing also works (shared), or one with a marketing channel. Its row says so in every list. */
export function isMarketing(account: Pick<AccountListItem, "lead_origin" | "shared" | "marketing_channel">): boolean {
  return account.lead_origin === "marketing" || Boolean(account.shared) || Boolean(account.marketing_channel);
}

/** A phone row has room for the word and the count; with no campaign, when it was last touched. */
function phoneOutreach(account: AccountListItem): string {
  const outreach = outreachOf(account);
  if (outreach && outreach.status !== "none") return `${outreachWord(outreach)}, ${formatNumber(outreach.done)} of ${formatNumber(outreach.total)}`;
  return account.last_touch_at ? formatRelative(account.last_touch_at) : "Never touched";
}
const muted = (value: string | null | undefined) => (value ? <span className="block max-w-44 truncate text-fg-muted">{value}</span> : <span className="text-fg-subtle">—</span>);

export function accountColumns(ctx: ColumnContext): ColumnDef<AccountListItem, unknown>[] {
  return [
    {
      id: "name_asc",
      header: "Account",
      enableSorting: true,
      meta: { sticky: true, className: "min-w-48" },
      cell: ({ row: { original: a, index } }) => (
        <Link to={`/accounts/${a.id}`} state={{ from: ctx.from }} data-tour={`accounts-row-${index}`} className="flex min-w-0 items-center gap-2.5 max-md:max-w-[calc(100vw-6rem)]">
          <Avatar name={a.name} shape="square" />
          <span className="min-w-0">
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-medium text-fg hover:underline">{a.name}</span>
              {ctx.marketing && a.shared ? (
                <Tooltip content="Also in Accounts, where its sourcing AE and SDR work it. The owners here are its marketing AE and SDR.">
                  <span>
                    <Tag color="blue">In Accounts</Tag>
                  </span>
                </Tooltip>
              ) : null}
              {a.is_customer && a.account_status !== "customer" ? <Tag color="green">Customer</Tag> : null}
              {/* Every list shows marketing's accounts too (Rakesh, 5 Nov), so the row says where it came from; Marketing Inbound needn't. */}
              {!ctx.marketing && isMarketing(a) ? <Tag color="purple">Marketing</Tag> : null}
            </span>
            <span className="block truncate text-xs text-fg-subtle max-md:hidden">{a.domain_unresolved ? <span className="text-warning">No real domain</span> : a.domain}</span>
            {/* On a phone the row is a two-line card, so nothing scrolls sideways. */}
            <span className="block truncate text-xs text-fg-muted md:hidden">
              {[labelFor(ctx.options?.statuses, a.account_status), a.agent_intent_score === null ? null : a.agent_intent_score >= 6 ? "High intent" : "Low intent", phoneOutreach(a)].filter(Boolean).join(" · ")}
            </span>
          </span>
        </Link>
      ),
    },
    {
      id: "channel",
      header: "Channel",
      meta: { className: "max-w-56 max-md:hidden" },
      cell: ({ row: { original: a } }) => <ChannelCell label={ctx.channelLabel(a.marketing_channel)} />,
    },
    { id: "intent", header: "Intent", enableSorting: true, meta: DESK, cell: ({ row: { original: a } }) => <IntentCell account={a} /> },
    {
      id: "status",
      header: "Status",
      meta: DESK,
      cell: ({ row: { original: a } }) => (
        <span className="flex items-center gap-1.5 whitespace-nowrap">
          <StatusCell status={a.account_status} options={ctx.options} onEdit={ctx.canEdit(a) ? () => ctx.onStatus(a) : undefined} />
          {a.held_for_rep_data ? <Tag color="amber">held - waiting for rep data</Tag> : null}
        </span>
      ),
    },
    {
      id: "motion",
      header: "Motion",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: a } }) => (a.motion ? <Tag color="blue">{a.motion_label ?? a.motion}</Tag> : <span className="text-fg-subtle">Not set</span>),
    },
    { id: "team", header: "Team", meta: DESK, cell: ({ row: { original: a } }) => <TeamCell account={a} team={ctx.team} canAssign={ctx.canAssign} marketing={ctx.marketing && a.shared} /> },
    {
      id: "assigned",
      header: "Assigned",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: a } }) => <AssignedCell at={a.assigned_at} owned={Boolean(a.owner || a.sdr)} />,
    },
    { id: "prospects", header: "People", meta: { className: "tabular-nums max-md:hidden" }, cell: ({ row: { original: a } }) => <PeopleCell account={a} from={ctx.from} /> },
    { id: "outreach", header: "Outreach", meta: DESK, cell: ({ row: { original: a } }) => <OutreachCell account={a} from={ctx.from} /> },
    {
      id: "touched",
      header: "Last touch",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: a } }) => <span className="whitespace-nowrap text-fg-muted">{a.last_touch_at ? formatRelative(a.last_touch_at) : "Never"}</span>,
    },
    {
      id: "recent",
      header: "Added",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: a } }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(a.created_at)}</span>,
    },
    { id: "icp_desc", header: "Fit", enableSorting: true, meta: DESK, cell: ({ row: { original: a } }) => <FitTag account={a} /> },
    {
      id: "signals",
      header: "Signals",
      meta: DESK,
      cell: ({ row: { original: a } }) => {
        const tags = [...(a.high_intent_title ? [a.high_intent_title] : []), ...a.events, ...(a.priority_tag ? [a.priority_tag] : []), ...(isMarketing(a) ? ["Marketing"] : [])];
        if (!tags.length) return <span className="text-fg-subtle">—</span>;
        return (
          <Tooltip content={tags.join(" · ")}>
            <span className="block max-w-64 truncate text-fg-muted">{tags.join(" · ")}</span>
          </Tooltip>
        );
      },
    },
    { id: "industry", header: "Industry", meta: DESK, cell: ({ row: { original: a } }) => muted(a.industry) },
    {
      id: "employees",
      header: "Employees",
      meta: { className: "tabular-nums max-md:hidden" },
      cell: ({ row: { original: a } }) => (a.employee_count === null ? <span className="text-fg-subtle">—</span> : <span className="text-fg-muted">{formatNumber(a.employee_count)}</span>),
    },
    { id: "hq", header: "Headquarters", meta: DESK, cell: ({ row: { original: a } }) => muted(a.headquarters) },
    { id: "funding", header: "Funding", meta: DESK, cell: ({ row: { original: a } }) => muted(a.funding_stage) },
    {
      id: "disposition",
      header: "Disposition",
      meta: DESK,
      cell: ({ row: { original: a } }) => (a.disposition ? <Tag color={dispositionColor(a.disposition)}>{labelFor(ctx.options?.dispositions, a.disposition)}</Tag> : <span className="text-fg-subtle">—</span>),
    },
    { id: "lane", header: "Lane", meta: DESK, cell: ({ row: { original: a } }) => muted(labelFor(ctx.options?.lanes, a.recommended_outreach_lane)) },
  ];
}
