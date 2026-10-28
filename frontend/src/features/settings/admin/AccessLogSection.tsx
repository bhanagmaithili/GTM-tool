import { ScrollText } from "lucide-react";
import { useState } from "react";

import { useGetAccessLog } from "@/shared/api/generated/access/access";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { EmptyState, ErrorState, Select, Skeleton } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";

/** Who viewed as whom, changed a permission or a teammate, exported, deleted in bulk or wiped, newest first. */
export function AccessLogSection(_props: SectionProps) {
  const [action, setAction] = useState("");
  const query = useGetAccessLog(action ? { action, limit: 300 } : { limit: 300 });
  const actions = query.data?.actions ?? {};

  return (
    <SettingsCard
      title="Access log"
      icon={<ScrollText aria-hidden className="size-4 text-fg-muted" />}
      description="Kept for good: nobody can change or delete an entry, admins included."
      actions={
        <Select aria-label="What happened" value={action} onChange={(event) => setAction(event.target.value)} className="h-8 w-56">
          <option value="">Everything</option>
          {Object.entries(actions).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </Select>
      }
    >
      {query.isLoading ? (
        <Skeleton className="m-4 h-40" />
      ) : query.error || !query.data ? (
        <ErrorState title="Couldn't load the access log" />
      ) : query.data.items.length ? (
        <ul className="divide-y divide-line-subtle">
          {query.data.items.map((event) => (
            <li key={event.id} className="flex gap-3 px-4 py-2.5 text-sm">
              <time dateTime={event.occurred_at} title={formatDateTime(event.occurred_at)} className="w-24 shrink-0 pt-0.5 text-xs text-fg-subtle">
                {formatRelative(event.occurred_at)}
              </time>
              <div className="min-w-0 flex-1">
                <p className="break-words text-fg">{event.summary}</p>
                <p className="text-xs text-fg-muted">
                  {`${event.action_label} · ${event.actor?.name ?? "Someone"}`}
                  {event.impersonated_by ? `, while ${event.impersonated_by.name} was viewing as them` : ""}
                </p>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={action ? "Nothing of that kind yet" : "Nothing logged yet"} description="View-as sessions, permission and teammate changes, exports, bulk deletes and wipes show up here." />
      )}
    </SettingsCard>
  );
}
