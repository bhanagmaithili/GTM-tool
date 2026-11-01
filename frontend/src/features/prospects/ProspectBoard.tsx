import { Phone } from "lucide-react";
import { Link } from "react-router-dom";

import type { ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Avatar, Skeleton, Tag } from "@/shared/ui";
import { ProspectFlags } from "./ProspectFlags";

const NONE = "__none__";

interface Props {
  rows: ProspectListItem[] | undefined;
  options: ProspectOptions | undefined;
  now: Date;
  linkState: object;
  onCall?: (prospect: ProspectListItem) => void;
}

/** This page of prospects in columns by status: where each person stands at a glance. */
export function ProspectBoard({ rows, options, now, linkState, onCall }: Props) {
  if (!rows) {
    return (
      <div className="flex gap-3 overflow-x-auto p-4 md:px-6">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-64 w-64 shrink-0" />
        ))}
      </div>
    );
  }
  const known = (options?.statuses ?? []).map((status) => status.value);
  const others = [...new Set(rows.map((row) => row.status).filter((status): status is string => Boolean(status) && !known.includes(status as string)))];
  const columns = [...known, ...others, NONE]
    .map((status) => ({ status, items: rows.filter((row) => (row.status ?? NONE) === status) }))
    .filter((column) => column.items.length || column.status !== NONE);

  return (
    <div className="flex min-h-0 flex-1 gap-3 overflow-x-auto p-4 md:px-6">
      {columns.map(({ status, items }) => (
        <section key={status} aria-label={status === NONE ? "No status" : (labelOf(options?.statuses, status) ?? status)} className="flex w-64 shrink-0 flex-col rounded-lg bg-surface-raised">
          <header className="flex items-center gap-2 px-3 py-2">
            {status === NONE ? <Tag>No status</Tag> : <Tag color={colorOf(options?.statuses, status)} dot>{labelOf(options?.statuses, status)}</Tag>}
            <span className="text-xs text-fg-muted tabular-nums">{items.length}</span>
          </header>
          <ul className="flex min-h-0 flex-col gap-1.5 overflow-y-auto px-2 pb-2">
            {items.map((p) => (
              <li key={p.id} className="rounded-md border border-line bg-surface p-2 text-sm shadow-card">
                <div className="flex items-start gap-2">
                  <Avatar name={p.name} size="sm" />
                  <Link to={`/prospects/${p.id}`} state={linkState} className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-fg hover:underline">{p.name || "Unnamed"}</span>
                    <span className="block truncate text-xs text-fg-muted">{[p.title, p.account?.name].filter(Boolean).join(" · ") || "No title"}</span>
                  </Link>
                  {p.phone && onCall && !p.do_not_contact ? (
                    <button type="button" aria-label={`Call ${p.name}`} onClick={() => onCall(p)} className="grid size-6 shrink-0 place-items-center rounded text-success hover:bg-surface-overlay">
                      <Phone className="size-3.5" />
                    </button>
                  ) : null}
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-fg-subtle">
                  <ProspectFlags prospect={p} now={now} />
                  {p.call_disposition ? <Tag color={colorOf(options?.call_outcomes, p.call_disposition)}>{labelOf(options?.call_outcomes, p.call_disposition)}</Tag> : null}
                  <span>{p.last_touch_at ? `Touched ${formatRelative(p.last_touch_at, now)}` : "Never touched"}</span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
