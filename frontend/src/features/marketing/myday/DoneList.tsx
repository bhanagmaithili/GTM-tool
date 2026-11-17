import { Link } from "react-router-dom";

import { Card, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { useMyDayTab } from "./teamTypes";

/** Finished items, newest first (the server sends the last 100). */
export function DoneList() {
  const query = useMyDayTab("done");
  if (query.error) return <ErrorState title="Couldn't load what is done" />;
  if (query.isLoading) return <Skeleton className="h-24" />;
  const items = query.data?.items ?? [];
  if (!items.length) return <EmptyState title="Nothing done yet" description="Finished items show here, newest first." />;
  return (
    <Card>
      <ul className="divide-y divide-line-subtle">
        {items.map((item) => (
          <li key={item.key} className="flex flex-col gap-1 px-4 py-2.5 text-sm sm:flex-row sm:items-center sm:gap-3">
            {item.task_id ? (
              <Link to={`/marketing/my-day?tab=done&task=${item.task_id}`} className="min-w-0 font-medium hover:underline sm:flex-1">
                {item.title}
              </Link>
            ) : (
              <span className="min-w-0 font-medium sm:flex-1">{item.title}</span>
            )}
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <Tag color="gray">{item.event_name ? `${item.tag_label} · ${item.event_name}` : item.tag_label}</Tag>
              {item.owner_name ? <span className="text-xs text-fg-muted">{item.owner_name}</span> : null}
              {item.due_on ? <span className="text-xs tabular-nums text-fg-muted">{item.due_on}</span> : null}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
