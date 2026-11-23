import type { ColumnDef } from "@tanstack/react-table";
import { Phone } from "lucide-react";
import { Link } from "react-router-dom";

import type { ProspectListItem, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import type { ColumnOption } from "@/shared/lib/columns";
import { formatDateTime, formatRelative, humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { requestWorkspace } from "@/shared/session/workspace";
import { Avatar, Tag, Tooltip } from "@/shared/ui";
import { AssignedCell } from "@/features/accounts/AssignedCell";
import type { AccountsPersona } from "@/features/accounts/persona";
import { ChannelCell } from "@/features/marketing/ChannelCell";
import { CampaignCell } from "./CampaignCell";
import { AccountCell, Dash, LocalTime, OptionTag, OriginTag, ProspectOwnerCell, ProspectStatusCell } from "./ProspectCells";
import { emailState } from "./agentFields";
import { FindEmail } from "./FindEmail";
import { telHref } from "./links";
import { BuyingRoleTag, TopFlag } from "./ProspectFlags";
import { EmailAddress, ReachCell } from "./ReachCell";
import { ProspectTeamCell } from "./TeamCell";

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
  /** Reviewers and admins also see a domain to confirm as the row's flag. */
  reviewer?: boolean;
}

/** Every column a person can show, in the default order. Ids that sort match the sort keys. */
export const PROSPECT_COLUMNS: ColumnOption[] = [
  { id: "name_asc", label: "Prospect", locked: true },
  { id: "company_asc", label: "Account" },
  { id: "local_time", label: "Local time", defaultHidden: true },
  { id: "channel", label: "Channel" },
  { id: "persona", label: "Buying role" },
  { id: "reach", label: "Reach" },
  { id: "campaign", label: "Campaign" },
  { id: "call", label: "Last call" },
  { id: "team", label: "Team", defaultHidden: true },
  { id: "assigned", label: "Assigned", defaultHidden: true },
  { id: "touched", label: "Last touch" },
  { id: "recent", label: "Added", defaultHidden: true },
  { id: "status", label: "Status", defaultHidden: true },
  { id: "followup", label: "Follow-up", defaultHidden: true },
  { id: "email", label: "Email address", defaultHidden: true },
  { id: "phone", label: "Phone number", defaultHidden: true },
  { id: "sdr", label: "SDR", defaultHidden: true },
  { id: "ae", label: "AE", defaultHidden: true },
  { id: "linkedin", label: "LinkedIn status", defaultHidden: true },
  { id: "sequence", label: "Old sequence status", defaultHidden: true },
  { id: "events", label: "Events", defaultHidden: true },
  { id: "source", label: "Source", defaultHidden: true },
];

/** The same columns, with what this persona sees before choosing anything. */
export function columnsForPersona(persona: AccountsPersona): ColumnOption[] {
  // AEs and SDRs see what time it is for each person (spec 41.1).
  const on = persona === "ops" ? ["team", "recent"] : persona === "lead" ? ["team"] : persona === "marketing" ? ["team", "recent"] : ["local_time"];
  const off = persona === "ops" || persona === "marketing" ? ["campaign", "call"] : persona === "lead" ? ["call"] : [];
  return PROSPECT_COLUMNS.map((column) => (on.includes(column.id) ? { ...column, defaultHidden: false } : off.includes(column.id) ? { ...column, defaultHidden: true } : column));
}

const DESK = { className: "max-md:hidden" };

const muted = (value: string | null | undefined) => (value ? <span className="block max-w-56 truncate text-fg-muted">{value}</span> : <Dash />);

export function prospectColumns(ctx: ColumnContext): ColumnDef<ProspectListItem, unknown>[] {
  const o = ctx.options;
  return [
    {
      id: "name_asc",
      header: "Prospect",
      enableSorting: true,
      meta: { sticky: true, className: "min-w-60 max-w-72" },
      cell: ({ row: { original: p, index } }) => (
        <div className="min-w-0">
          <Link to={`/prospects/${p.id}`} state={ctx.linkState} data-tour={`prospects-row-${index}`} className="flex min-w-0 items-center gap-2.5">
            <Avatar name={p.name} />
            <span className="min-w-0">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="truncate font-medium text-fg hover:underline">{p.name || "Unnamed"}</span>
                <TopFlag prospect={p} now={ctx.now} reviewer={ctx.reviewer} />
              </span>
              <span className="block max-w-52 truncate text-xs text-fg-subtle max-md:hidden">{p.title ?? "No title"}</span>
              <OriginTag prospect={p} channelName={ctx.channelLabel} />
            </span>
          </Link>
          <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-fg-muted md:hidden">
            <span className="min-w-0 truncate">{[p.account?.name, p.last_touch_at ? formatRelative(p.last_touch_at, ctx.now) : "Never touched"].filter(Boolean).join(" · ")}</span>
            <ReachCell p={p} now={ctx.now} onCall={ctx.onCall} />
          </div>
        </div>
      ),
    },
    { id: "local_time", header: "Local time", meta: DESK, cell: ({ row: { original: p } }) => <LocalTime timezone={p.timezone} source={p.timezone_source} now={ctx.now} /> },
    {
      id: "company_asc",
      header: "Account",
      enableSorting: true,
      meta: { className: "min-w-32 max-w-36 max-md:hidden" },
      cell: ({ row: { original: p } }) => <AccountCell account={p.account} mismatch={false} options={o} href={ctx.accountHref} compact />,
    },
    {
      id: "channel",
      header: "Channel",
      meta: { className: "max-w-56 max-md:hidden" },
      cell: ({ row: { original: p } }) => <ChannelCell label={ctx.channelLabel?.(p.marketing_channel) ?? ""} />,
    },
    { id: "reach", header: "Reach", meta: DESK, cell: ({ row: { original: p, index } }) => <ReachCell p={p} now={ctx.now} onCall={ctx.onCall} tour={`prospects-reach-${index}`} /> },
    { id: "campaign", header: "Campaign", meta: DESK, cell: ({ row: { original: p } }) => <CampaignCell p={p} /> },
    {
      id: "assigned",
      header: "Assigned",
      enableSorting: true,
      meta: DESK,
      // Partnerships' owners live on the company, so there is no date to show there.
      cell: ({ row: { original: p } }) => <AssignedCell at={p.assigned_at} owned={requestWorkspace() !== "partner" && Boolean(p.owner || p.sdr)} />,
    },
    { id: "team", header: "Team", meta: DESK, cell: ({ row: { original: p } }) => <ProspectTeamCell prospect={p} team={ctx.team} canAssign={ctx.canAssign(p)} /> },
    {
      id: "status",
      header: "Status",
      meta: DESK,
      cell: ({ row: { original: p } }) => <ProspectStatusCell status={p.status} options={o?.statuses} onEdit={ctx.canEdit(p) ? () => ctx.onStatus(p) : undefined} />,
    },
    // The id stays "persona" so saved column layouts and the account's prospect list keep this column.
    { id: "persona", header: "Buying role", meta: DESK, cell: ({ row: { original: p } }) => (p.buying_role ? <BuyingRoleTag value={p.buying_role} /> : <Dash />) },
    {
      id: "call",
      header: "Last call",
      meta: DESK,
      cell: ({ row: { original: p } }) => (
        <span className="flex items-center gap-1.5 whitespace-nowrap">
          {p.call_disposition ? (
            <Tooltip content={labelOf(o?.call_outcomes, p.call_disposition) ?? p.call_disposition}>
              <span className="min-w-0">
                <OptionTag options={o?.call_outcomes} value={p.call_disposition} className="max-w-28" />
              </span>
            </Tooltip>
          ) : <span className="text-fg-subtle">{p.calls ? "No outcome" : "Not called"}</span>}
          {p.calls ? <span className="text-xs text-fg-subtle tabular-nums">· {p.calls}</span> : null}
        </span>
      ),
    },
    {
      id: "followup",
      header: "Follow-up",
      enableSorting: true,
      meta: DESK,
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
      meta: DESK,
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
      meta: { className: "max-w-64 max-md:hidden" },
      cell: ({ row: { original: p } }) => {
        if (!p.email) return <FindEmail prospectId={p.id} status={p.email_status} />;
        const state = emailState(p);
        return (
          <span className="flex min-w-0 items-center gap-1.5">
            {p.do_not_contact ? (
              <span className="truncate text-fg-subtle">{p.email}</span>
            ) : (
              <EmailAddress p={p} />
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
    {
      id: "sdr",
      header: "SDR",
      meta: { className: "min-w-36 max-md:hidden" },
      cell: ({ row: { original: p } }) => <ProspectOwnerCell prospectId={p.id} role="sdr" person={p.sdr} team={ctx.team} canAssign={ctx.canAssign(p)} fromAccount={Boolean(p.account)} compact />,
    },
    {
      id: "ae",
      header: "AE",
      meta: { className: "min-w-36 max-md:hidden" },
      cell: ({ row: { original: p } }) => <ProspectOwnerCell prospectId={p.id} role="ae" person={p.owner} team={ctx.team} canAssign={ctx.canAssign(p)} fromAccount={Boolean(p.account)} compact />,
    },
    {
      id: "touched",
      header: "Last touch",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: p } }) => <span className="whitespace-nowrap text-fg-muted">{p.last_touch_at ? formatRelative(p.last_touch_at, ctx.now) : "Never"}</span>,
    },
    { id: "sequence", header: "Old sequence status", meta: DESK, cell: ({ row: { original: p } }) => <OptionTag options={o?.sequence_statuses} value={p.sequence_status} /> },
    { id: "linkedin", header: "LinkedIn status", meta: DESK, cell: ({ row: { original: p } }) => <OptionTag options={o?.linkedin_statuses} value={p.linkedin_status} /> },
    {
      id: "events",
      header: "Events",
      meta: DESK,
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
    { id: "source", header: "Source", meta: DESK, cell: ({ row: { original: p } }) => muted(p.lead_origin === "marketing" ? "Marketing" : p.lead_origin ? humanize(p.lead_origin) : "Sales") },
    {
      id: "recent",
      header: "Added",
      enableSorting: true,
      meta: DESK,
      cell: ({ row: { original: p } }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(p.created_at, ctx.now)}</span>,
    },
  ];
}
