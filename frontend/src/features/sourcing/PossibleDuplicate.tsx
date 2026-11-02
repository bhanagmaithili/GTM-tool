import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { QueueRow } from "@/shared/api/generated/model";
import { clearSourcedDuplicate, mergeSourcedDuplicate } from "@/shared/api/generated/sourcing/sourcing";
import { isApiError } from "@/shared/api/http";
import { humanize } from "@/shared/lib/format";
import { Badge, Button, toast } from "@/shared/ui";

/** What it might duplicate, whose that is, and the two answers. */
export function PossibleDuplicate({ row }: { row: QueueRow }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const settle = async (work: (id: string) => Promise<{ changed: number }>, done: string) => {
    setBusy(true);
    try {
      if ((await work(row.id)).changed) toast.success(done);
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/sourcing") });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  const about = [row.duplicate_owner, row.duplicate_status ? humanize(row.duplicate_status) : null].filter(Boolean).join(" · ");
  return (
    <span className="flex w-full flex-col items-start gap-1" onClick={(event) => event.stopPropagation()}>
      <Badge tone="warning">Possible duplicate</Badge>
      <span className="text-xs text-fg-muted">
        of{" "}
        {row.duplicate_of_id ? (
          <Link to={`/accounts/${row.duplicate_of_id}`} className="text-accent hover:underline">
            {row.duplicate_of_name ?? "an account"}
          </Link>
        ) : (
          (row.duplicate_of_name ?? "a record in the CRM")
        )}
        {about ? ` · ${about}` : ""}
      </span>
      <span className="flex gap-0.5">
        {row.duplicate_of_id ? (
          <Button size="xs" disabled={busy} onClick={() => void settle(mergeSourcedDuplicate, "Closed on the existing account")}>
            Merge
          </Button>
        ) : null}
        <Button size="xs" variant="ghost" disabled={busy} onClick={() => void settle(clearSourcedDuplicate, "Flag removed")}>
          Not a duplicate
        </Button>
      </span>
    </span>
  );
}
