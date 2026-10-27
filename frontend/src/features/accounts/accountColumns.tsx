import type { ColumnDef } from "@tanstack/react-table";

import type { AccountListItem, AccountOptions } from "@/shared/api/generated/model";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Avatar, Badge, Person, Tooltip } from "@/shared/ui";
import { labelFor, statusTone, tierTone } from "./labels";

export function accountColumns(options: AccountOptions | undefined): ColumnDef<AccountListItem, unknown>[] {
  return [
    {
      id: "name_asc",
      header: "Account",
      enableSorting: true,
      cell: ({ row: { original: a } }) => (
        <div className="flex min-w-56 items-center gap-2.5">
          <Avatar name={a.name} className="h-8 w-8 rounded-lg text-xs" />
          <div className="min-w-0">
            <div className="truncate font-medium text-fg">{a.name}</div>
            <div className="truncate text-xs text-fg-muted">
              {a.domain_unresolved ? <span className="text-warning">Domain unresolved</span> : a.domain}
              {a.industry ? ` · ${a.industry}` : ""}
            </div>
          </div>
        </div>
      ),
    },
    {
      id: "icp_desc",
      header: "ICP",
      enableSorting: true,
      cell: ({ row: { original: a } }) =>
        a.icp_score === null || a.icp_score === undefined ? (
          <span className="text-fg-subtle">—</span>
        ) : (
          <Badge tone={tierTone(a.icp_tier)}>
            {a.icp_score} · {labelFor(options?.tiers, a.icp_tier) ?? "Unscored"}
          </Badge>
        ),
    },
    {
      id: "status",
      header: "Status",
      enableSorting: false,
      cell: ({ row: { original: a } }) => (
        <div className="flex flex-wrap gap-1">
          {a.account_status ? (
            <Badge tone={statusTone(a.account_status)}>{labelFor(options?.statuses, a.account_status)}</Badge>
          ) : (
            <span className="text-fg-subtle">No status</span>
          )}
          {a.disposition ? <Badge>{labelFor(options?.dispositions, a.disposition)}</Badge> : null}
          {a.events.slice(0, 2).map((event) => (
            <Badge key={event} tone="info">
              {event}
            </Badge>
          ))}
        </div>
      ),
    },
    {
      id: "ae",
      header: "AE",
      enableSorting: false,
      cell: ({ row: { original: a } }) => <Person name={a.owner?.name} />,
    },
    {
      id: "sdr",
      header: "SDR",
      enableSorting: false,
      cell: ({ row: { original: a } }) => <Person name={a.sdr?.name} />,
    },
    {
      id: "prospects",
      header: "Prospects",
      enableSorting: false,
      cell: ({ row: { original: a } }) => <span className="tabular-nums">{formatNumber(a.prospect_count)}</span>,
    },
    {
      id: "hq",
      header: "HQ",
      enableSorting: false,
      cell: ({ row: { original: a } }) => (
        <span className="block max-w-40 truncate text-fg-muted">{a.headquarters ?? "—"}</span>
      ),
    },
    {
      id: "recent",
      header: "Added",
      enableSorting: true,
      cell: ({ row: { original: a } }) => (
        <Tooltip content={new Date(a.created_at).toLocaleString()}>
          <span className="whitespace-nowrap text-fg-muted">{formatRelative(a.created_at)}</span>
        </Tooltip>
      ),
    },
  ];
}
