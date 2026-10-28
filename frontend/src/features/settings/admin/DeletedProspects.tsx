import { UserX } from "lucide-react";
import { useState, type ReactNode } from "react";

import { ProspectHistory } from "@/features/prospects/ProspectHistory";
import type { DeletedProspect } from "@/shared/api/generated/model";
import { useGetProspectOptions, useListDeletedProspects } from "@/shared/api/generated/prospects/prospects";
import { formatDate } from "@/shared/lib/format";
import { useDebounced } from "@/shared/lib/useDebounced";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

const who = (row: DeletedProspect) => row.actor?.name ?? row.actor_name ?? "the system";

/** Prospects are deleted for good, so they can't come back; the activity log still names who deleted each one, and when. */
export function DeletedProspects({ query }: { query: string }) {
  const q = useDebounced(query.trim(), 300);
  const deleted = useListDeletedProspects(q ? { q } : undefined);
  const options = useGetProspectOptions({ query: { staleTime: 5 * 60_000 } });
  const [open, setOpen] = useState<DeletedProspect | null>(null);
  const rows = deleted.data ?? [];

  let body: ReactNode;
  if (deleted.isLoading) body = <Skeleton className="m-4 h-16" />;
  else if (deleted.error) body = <ErrorState title="Couldn't load deleted prospects" action={<Button onClick={() => void deleted.refetch()}>Try again</Button>} />;
  else if (!rows.length) body = <EmptyState title={q ? "No deleted prospect matches" : "No deleted prospects"} />;
  else
    body = rows.map((row) => (
      <div key={`${row.id}-${row.deleted_at}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm text-fg">{row.name || "A prospect with no name"}</p>
          <p className="truncate text-xs text-fg-muted">
            {[row.account_name, `Deleted by ${who(row)}`].filter(Boolean).join(" · ")}
          </p>
        </div>
        {row.via === "bulk" ? <Tag>Bulk delete</Tag> : null}
        <span className="text-xs text-fg-muted">{formatDate(row.deleted_at)}</span>
        <Button size="sm" variant="secondary" onClick={() => setOpen(row)}>
          History
        </Button>
      </div>
    ));

  return (
    <>
      <SettingsCard
        title="Deleted prospects"
        icon={<UserX aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag>{rows.length}</Tag>}
        description="Prospects are deleted for good, so they can't be restored. Each shows who deleted it and when; its history shows who added it and what changed."
      >
        {body}
      </SettingsCard>
      <Dialog
        open={open !== null}
        onOpenChange={(next) => (next ? undefined : setOpen(null))}
        side="right"
        title={open?.name || "Deleted prospect"}
        description={open ? `Deleted ${formatDate(open.deleted_at)} by ${who(open)}${open.account_name ? `, from ${open.account_name}` : ""}.` : undefined}
      >
        {open ? <ProspectHistory prospectId={open.id} options={options.data} /> : null}
      </Dialog>
    </>
  );
}
