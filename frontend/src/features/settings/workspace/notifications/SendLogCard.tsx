import type { ColumnDef } from "@tanstack/react-table";
import { keepPreviousData } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { useState } from "react";

import type { SendView, SendViewStatus } from "@/shared/api/generated/model";
import { useListNotificationSends } from "@/shared/api/generated/notifications/notifications";
import { formatRelative } from "@/shared/lib/format";
import { Badge, DataTable, Pagination, Select, Tag, type BadgeTone } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const PAGE = 25;
const STATUS: Record<SendViewStatus, { label: string; tone: BadgeTone }> = {
  pending: { label: "Queued", tone: "info" },
  sending: { label: "Sending", tone: "info" },
  waiting: { label: "Held for digest", tone: "neutral" },
  in_digest: { label: "In a digest", tone: "neutral" },
  sent: { label: "Sent", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  skipped: { label: "Skipped", tone: "warning" },
  deduped: { label: "Repeat, not sent", tone: "neutral" },
};

const COLUMNS: ColumnDef<SendView, unknown>[] = [
  {
    id: "rule",
    header: "Rule",
    meta: { className: "min-w-48" },
    cell: ({ row: { original: send } }) => (
      <span className="flex flex-wrap items-center gap-1.5">
        <span className="font-medium text-fg">{send.rule_name || send.event}</span>
        {send.is_test ? <Tag color="purple">Test</Tag> : null}
      </span>
    ),
  },
  {
    id: "status",
    header: "Status",
    cell: ({ row: { original: send } }) => <Badge tone={STATUS[send.status]?.tone ?? "neutral"}>{STATUS[send.status]?.label ?? send.status}</Badge>,
  },
  { id: "where", header: "Where", cell: ({ row: { original: send } }) => <span className="block max-w-56 truncate">{send.channel === "chat" ? (send.space_name ?? "Chat") : (send.recipients ?? []).join(", ") || "Email"}</span> },
  { id: "when", header: "When", cell: ({ row }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(row.original.created_at)}</span> },
  { id: "why", header: "Detail", cell: ({ row }) => <span className="block max-w-72 truncate text-fg-muted" title={row.original.error ?? undefined}>{row.original.error}</span> },
];

function Detail({ send }: { send: SendView }) {
  return (
    <div className="flex flex-col gap-1 bg-surface px-4 py-3 text-sm">
      {send.recipients?.length ? <p className="text-xs break-words text-fg-muted">To: {send.recipients.join(", ")}</p> : null}
      {send.subject ? <p className="font-medium break-words text-fg">{send.subject}</p> : null}
      {send.body ? <pre className="font-ui break-words whitespace-pre-wrap text-fg">{send.body}</pre> : <p className="text-fg-muted">Nothing was written, because it wasn't sent.</p>}
      {send.error ? <p className="text-xs break-words text-tag-amber-fg">{send.error}</p> : null}
    </div>
  );
}

/** Every send: as it went, or why it didn't. */
export function SendLogCard() {
  const [status, setStatus] = useState<SendViewStatus | "">("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const query = useListNotificationSends({ limit: PAGE, offset, ...(status ? { send_status: status } : {}) }, { query: { placeholderData: keepPreviousData, refetchInterval: 30_000 } });
  return (
    <SettingsCard
      title="Send log"
      icon={<ScrollText aria-hidden className="size-4 text-fg-muted" />}
      description="Every post and email, what it said, and how it went."
      actions={
        <Select
          aria-label="Filter the log"
          value={status}
          onChange={(change) => {
            setStatus(change.target.value as SendViewStatus | "");
            setOffset(0);
          }}
          className="h-8 w-40"
        >
          <option value="">Everything</option>
          {Object.entries(STATUS).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      }
    >
      <div className="min-w-0">
        <DataTable<SendView>
          columns={COLUMNS}
          rows={query.data?.items}
          getRowId={(send) => send.id}
          isLoading={query.isLoading}
          error={query.error}
          onRetry={() => query.refetch()}
          onRowClick={(send) => setOpen(open === send.id ? null : send.id)}
          renderExpanded={(send) => (send.id === open ? <Detail send={send} /> : null)}
          empty={<p className="px-4 py-3 text-sm text-fg-muted">Nothing's been sent yet.</p>}
        />
        <Pagination total={query.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      </div>
    </SettingsCard>
  );
}
