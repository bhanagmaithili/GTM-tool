import { PhoneOff } from "lucide-react";
import { Link } from "react-router-dom";

import { usePhoneNotFound } from "@/shared/api/generated/prospecting/prospecting";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton } from "@/shared/ui";
import { AddNumber } from "./NoNumber";

/** Everyone a lookup found no number for (4 Nov 2026), for admins and the Head of Sales: add one by hand, or leave them for now. */
export default function PhoneNotFoundPage() {
  const now = useNow();
  const { data: me } = useMe();
  const allowed = Boolean(me?.is_admin);
  const rows = usePhoneNotFound({ query: { enabled: allowed } });
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <PhoneOff />
          </IconMark>
        }
        title="Phone number not found"
        meta={rows.data ? String(rows.data.length) : undefined}
        description="People the call queue skipped for having no number, where Re-enrich found none. Add a number and they're back in the queue."
      />
      <div className="px-4 py-5 md:px-6">
        {!allowed && me ? (
          <EmptyState title="This queue is for admins and the Head of Sales." />
        ) : rows.isLoading ? (
          <Skeleton className="h-40" />
        ) : rows.error ? (
          <ErrorState title="The queue didn't load" action={<Button onClick={() => void rows.refetch()}>Try again</Button>} />
        ) : rows.data?.length ? (
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {rows.data.map((row) => (
              <li key={row.prospect_id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3">
                <div className="min-w-0 flex-1 basis-64">
                  <Link to={`/prospects/${row.prospect_id}`} className="font-medium text-fg hover:underline">
                    {row.name}
                  </Link>
                  {row.title ? <span className="text-sm text-fg-muted"> · {row.title}</span> : null}
                  {row.account_id ? (
                    <Link to={`/accounts/${row.account_id}`} className="text-sm text-fg-muted hover:underline">
                      {" "}
                      · {row.account}
                    </Link>
                  ) : null}
                  <p className="text-xs text-fg-muted">
                    AE {row.ae ?? "none"} · SDR {row.sdr ?? "none"}
                    {row.looked_up_at ? ` · Looked up ${formatRelative(row.looked_up_at, now)}${row.looked_up_by ? ` by ${row.looked_up_by}` : ""}` : ""}
                  </p>
                </div>
                <AddNumber prospectId={row.prospect_id} onSaved={() => void rows.refetch()} />
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="Nobody's waiting for a number." />
        )}
      </div>
    </Page>
  );
}
