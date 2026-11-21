import { useState } from "react";

import { useMe } from "@/shared/session/me";
import { isAdminRole } from "@/shared/session/roles";
import { cn } from "@/shared/lib/cn";
import { Button, Card, ErrorState, Skeleton } from "@/shared/ui";
import { useViewerZone } from "../review/useViewerZone";
import { ReviewLoadCard } from "../ReviewLoadCard";
import { DefaultApprover } from "./DefaultApprover";
import { MyDayRow } from "./MyDayRow";
import { MyDayTiles } from "./MyDayTiles";
import { TriggeredSteps } from "./TriggeredSteps";
import { isOlder, OlderFold } from "./OlderFold";
import type { MyDayGroup, MyDayTab, MyDayTag } from "./types";
import { useMarketingMyDay } from "./useMarketingMyDay";

const GROUPS: { key: MyDayGroup; label: string }[] = [
  { key: "overdue", label: "Overdue" },
  { key: "today", label: "Today" },
  { key: "this_week", label: "This week" },
  { key: "later", label: "Later" },
  { key: "no_date", label: "No date" }, // always last, on My day and on Upcoming
];

/**
 * The body of Marketing's My day: one list grouped only by time, with tag chips to narrow it. The Tabs page mounts it as the
 * "My day" and "Upcoming" tab content. The tiles, review load and approver setting belong to My day only.
 */
export function MarketingMyDayList({ tab = "my_day" }: { tab?: Extract<MyDayTab, "my_day" | "upcoming"> }) {
  const [tag, setTag] = useState<MyDayTag | "">("");
  const zone = useViewerZone(); // the person's work zone, else their browser's, else IST: never a bare UTC
  const { data, isLoading, error, refetch } = useMarketingMyDay(tab, tag, zone);
  const me = useMe().data;
  const mine = tab === "my_day";
  return (
    <div className="flex flex-col gap-5">
      {mine ? <MyDayTiles open={data?.counts.open} approve={data?.counts.to_approve} /> : null}
      {mine ? <ReviewLoadCard /> : null}
      {mine ? <TriggeredSteps /> : null}
      {data?.tags.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by kind">
          {data.tags.map((t) => (
            <button
              key={t.tag}
              type="button"
              aria-pressed={tag === t.tag}
              onClick={() => setTag(tag === t.tag ? "" : t.tag)}
              className={cn("inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-sm", tag === t.tag ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg")}
            >
              {t.label} <span className="font-semibold tabular-nums">{t.n}</span>
            </button>
          ))}
        </div>
      ) : null}
      {error ? (
        <ErrorState title="Couldn't load your list" action={<Button onClick={() => void refetch()}>Try again</Button>} />
      ) : isLoading ? (
        <Skeleton className="h-40" />
      ) : data && data.items.length ? (
        GROUPS.map(({ key, label }) => {
          const rows = data.items.filter((item) => item.group === key);
          if (!rows.length) return null;
          const older = rows.filter((item) => isOlder(item, data.today));
          return (
            <Card key={key}>
              <h2 className="border-b border-line-subtle px-4 py-2.5 text-sm font-medium">
                {label} <span className="tabular-nums text-fg-muted">{rows.length}</span>
              </h2>
              <ul className="divide-y divide-line-subtle">
                {rows.filter((item) => !older.includes(item)).map((item) => (
                  <MyDayRow key={item.key} item={item} />
                ))}
                <OlderFold rows={older} />
              </ul>
            </Card>
          );
        })
      ) : (
        <Card>
          <p className="px-4 py-3 text-sm text-fg-muted">{tag ? "Nothing of this kind." : mine ? "Nothing due. New tasks show here." : "Nothing coming up."}</p>
        </Card>
      )}
      {mine && isAdminRole(me?.role) ? <DefaultApprover /> : null}
    </div>
  );
}
