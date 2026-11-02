import type { ColumnDef } from "@tanstack/react-table";
import { Mail, Phone } from "lucide-react";
import { Link } from "react-router-dom";

import type { ProspectListItem, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import type { ColumnOption } from "@/shared/lib/columns";
import { formatDateTime, formatRelative, humanize } from "@/shared/lib/format";
import { Avatar, Tag, Tooltip } from "@/shared/ui";
import { ChannelCell } from "@/features/marketing/ChannelCell";
import { AccountCell, Dash, LocalTime, OptionTag, ProspectOwnerCell, ProspectStatusCell } from "./ProspectCells";
import { emailState } from "./agentFields";
import { FindEmail } from "./FindEmail";
import { gmailCompose, telHref } from "./links";
import { BuyingRoleTag, ProspectFlags } from "./ProspectFlags";

export interface ColumnContext {
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
  canEdit: (prospect: ProspectListItem) => boolean;
  canAssign: (prospect: ProspectListItem) => boolean;
  onStatus: (prospect: ProspectListItem) => void;
  accountHref: (accountId: string) => string;
  /** Router state for the record link, so its back link returns here. */
  linkState: object;
  now: Date;
  /** Opens the call screen; absent for people who can't log calls. */
  onCall?: (prospect: ProspectListItem) => void;
  /** "LinkedIn Ads · Big Book Campaign" for a stored channel; lists without the Channel column leave it out. */
  channelLabel?: (value: string | null | undefined) => string;
}

/** Every column a person can show, in the default order. Ids that sort match the sort keys. */
export const PROSPECT_COLUMNS: ColumnOption[] = [
  { id: "name_asc", label: "Prospect", locked: true },
  { id: "company_asc", label: "Account" },
  { id: "channel", label: "Channel" },
  { id: "status", label: "Status" },
  { id: "persona", label: "Buying role" },
  { id: "call", label: "Last call" },
  { id: "followup", label: "Follow-up" },
  { id: "phone", label: "Phone" },
  { id: "email", label: "Email" },
  { id: "local_time", label: "Local time" },
  { id: "sdr", label: "SDR" },
  { id: "ae", label: "AE" },
  { id: "touched", label: "Last touch" },
  { id: "sequence", label: "Sequence", defaultHidden: true },
  { id: "linkedin", label: "LinkedIn", defaultHidden: true },
  { id: "events", label: "Events", defaultHidden: true },
  { id: "source", label: "Source", defaultHidden: true },
  { id: "recent", label: "Added", defaultHidden: true },
];

const muted = (value: string | null | undefined) => (value ? <span className="block max-w-56 truncate text-fg-muted">{value}</span> : <Dash />);

export function prospectColumns(ctx: ColumnContext): ColumnDef<ProspectListItem, unknown>[] {
  const o = ctx.options;
  return [
    {
      id: "name_asc",
      header: "Prospect",
      enableSorting: true,
      meta: { sticky: true, className: "min-w-60" },
      cell: ({ row: { original: p } }) => (
        <Link to={`/prospects/${p.id}`} state={ctx.linkState} className="flex min-w-0 items-center gap-2.5 py-1">
          <Avatar name={p.name} />
          <span className="min-w-0">
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-medium text-fg hover:underline">{p.name || "Unnamed"}</span>
              <ProspectFlags prospect={p} now={ctx.now} />
            </span>
            <span className="block max-w-56 truncate text-xs text-fg-subtle">{p.title ?? "No title"}</span>
          </span>
        </Link>
      ),
    },
    {
      id: "company_asc",
      header: "Account",
      enableSorting: true,
      meta: { className: "min-w-44 max-w-72" },
      cell: ({ row: { original: p } }) => <AccountCell account={p.account} mismatch={p.domain_mismatch} options={o} href={ctx.accountHref} />,
    },
    {
      id: "channel",
      header: "Channel",
      meta: { className: "max-w-56" },
      cell: ({ row: { original: p } }) => <ChannelCell label={ctx.channelLabel?.(p.marketing_channel) ?? ""} />,
    },
    {
      id: "status",
      header: "Status",
      cell: ({ row: { original: p } }) => <ProspectStatusCell status={p.status} options={o?.statuses} onEdit={ctx.canEdit(p) ? () => ctx.onStatus(p) : undefined} />,
    },
    // The id stays "persona" so saved column layouts and the account's prospect list keep this column.
    { id: "persona", header: "Buying role", cell: ({ row: { original: p } }) => (p.buying_role ? <BuyingRoleTag value={p.buying_role} /> : <Dash />) },
    {
      id: "call",
      header: "Last call",
      meta: { className: "min-w-40" },
      cell: ({ row: { original: p } }) => (
        <span className="flex min-w-0 flex-col items-start gap-0.5">
          {p.call_disposition ? (
            <OptionTag options={o?.call_outcomes} value={p.call_disposition} />
          ) : (
            <span className="text-fg-subtle">{p.calls ? "No outcome logged" : "Not called"}</span>
          )}
          {p.calls ? <span className="text-xs text-fg-subtle tabular-nums">{p.calls === 1 ? "1 call" : `${p.calls} calls`}</span> : null}
        </span>
      ),
    },
    {
      id: "followup",
      header: "Follow-up",
      enableSorting: true,
      cell: ({ row: { original: p } }) => {
        if (!p.next_followup_at) return <Dash />;
        const overdue = new Date(p.next_followup_at) < ctx.now;
        return (
          <Tooltip content={formatDateTime(p.next_followup_at)}>
            <span className={overdue ? "whitespace-nowrap text-danger" : "whitespace-nowrap text-fg"}>{formatRelative(p.next_followup_at, ctx.now)}</span>
          </Tooltip>
        );
      },
    },
    {
      id: "phone",
      header: "Phone",
      cell: ({ row: { original: p } }) =>
        p.phone && p.do_not_contact ? (
          <span className="whitespace-nowrap text-fg-subtle">{p.phone}</span>
        ) : p.phone && ctx.onCall ? (
          <button
            type="button"
            onClick={() => ctx.onCall?.(p)}
            title={`Call ${p.name || "them"}`}
            className="inline-flex items-center gap-1.5 rounded-md border border-line px-2 py-0.5 whitespace-nowrap text-fg hover:border-fg-subtle hover:bg-surface-overlay"
          >
            <Phone aria-hidden className="size-3.5 text-success" /> {p.phone}
            {p.phone_status === "invalid" ? <Tag color="red">Invalid</Tag> : null}
          </button>
        ) : p.phone ? (
          <a href={telHref(p.phone)} className="inline-flex items-center gap-1.5 whitespace-nowrap text-fg hover:underline">
            <Phone aria-hidden className="size-3.5 text-fg-subtle" /> {p.phone}
          </a>
        ) : (
          <Dash />
        ),
    },
    {
      id: "email",
      header: "Email",
      meta: { className: "max-w-64" },
      cell: ({ row: { original: p } }) => {
        if (!p.email) return <FindEmail prospectId={p.id} status={p.email_status} />;
        const state = emailState(p);
        return (
          <span className="flex min-w-0 items-center gap-1.5">
            {p.do_not_contact ? (
              <span className="truncate text-fg-subtle">{p.email}</span>
            ) : (
              <a href={gmailCompose(p.email)} target="_blank" rel="noreferrer" title={`Email ${p.email} in Gmail`} className="flex min-w-0 items-center gap-1.5 text-fg hover:underline">
                <Mail aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
                <span className="truncate">{p.email}</span>
              </a>
            )}
            <Tooltip content={state.hint}>
              <span className="shrink-0">
                <Tag color={state.sendable ? undefined : "red"}>{state.label}</Tag>
              </span>
            </Tooltip>
          </span>
        );
      },
    },
    { id: "local_time", header: "Local time", cell: ({ row: { original: p } }) => <LocalTime timezone={p.timezone} now={ctx.now} /> },
    {
      id: "sdr",
      header: "SDR",
      meta: { className: "min-w-36" },
      cell: ({ row: { original: p } }) => <ProspectOwnerCell prospectId={p.id} role="sdr" person={p.sdr} team={ctx.team} canAssign={ctx.canAssign(p)} compact />,
    },
    {
      id: "ae",
      header: "AE",
      meta: { className: "min-w-36" },
      cell: ({ row: { original: p } }) => <ProspectOwnerCell prospectId={p.id} role="ae" person={p.owner} team={ctx.team} canAssign={ctx.canAssign(p)} compact />,
    },
    {
      id: "touched",
      header: "Last touch",
      enableSorting: true,
      cell: ({ row: { original: p } }) => (p.last_touch_at ? <span className="whitespace-nowrap text-fg-muted">{formatRelative(p.last_touch_at, ctx.now)}</span> : <Dash />),
    },
    { id: "sequence", header: "Sequence", cell: ({ row: { original: p } }) => <OptionTag options={o?.sequence_statuses} value={p.sequence_status} /> },
    { id: "linkedin", header: "LinkedIn", cell: ({ row: { original: p } }) => <OptionTag options={o?.linkedin_statuses} value={p.linkedin_status} /> },
    {
      id: "events",
      header: "Events",
      cell: ({ row: { original: p } }) =>
        p.events.length ? (
          <Tooltip content={p.events.join(" · ")}>
            <span className="flex max-w-52 items-center gap-1">
              <Tag color="purple">{p.events[0]}</Tag>
              {p.events.length > 1 ? <span className="text-xs text-fg-subtle">+{p.events.length - 1}</span> : null}
            </span>
          </Tooltip>
        ) : (
          <Dash />
        ),
    },
    { id: "source", header: "Source", cell: ({ row: { original: p } }) => muted(p.lead_origin === "marketing" ? "Marketing" : p.lead_origin ? humanize(p.lead_origin) : "Sales") },
    {
      id: "recent",
      header: "Added",
      enableSorting: true,
      cell: ({ row: { original: p } }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(p.created_at, ctx.now)}</span>,
    },
  ];
}
