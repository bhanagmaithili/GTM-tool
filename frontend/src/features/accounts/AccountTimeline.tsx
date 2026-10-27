import { useInfiniteQuery } from "@tanstack/react-query";
import { CalendarDays, Linkedin, Mail, MessageSquare, Phone, Sparkles, type LucideIcon } from "lucide-react";

import { getAccountTimeline, getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import type { TimelineEvent } from "@/shared/api/generated/model";
import { formatDateTime, formatRelative, humanize } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton, Tooltip } from "@/shared/ui";

const ICONS: Record<string, LucideIcon> = {
  call: Phone,
  email: Mail,
  linkedin: Linkedin,
  meeting: CalendarDays,
  comment: MessageSquare,
};

function EventRow({ event }: { event: TimelineEvent }) {
  const Icon = ICONS[event.kind] ?? Sparkles;
  const duration = typeof event.details.call_duration === "number" ? Math.round(event.details.call_duration / 60) : null;
  return (
    <li className="group/event relative flex gap-3 pb-6 last:pb-0">
      {/* The rail joining one event to the next. */}
      <span aria-hidden className="absolute top-8 bottom-0 left-3.5 w-px bg-line group-last/event:hidden" />
      <span className="relative grid size-7 shrink-0 place-items-center rounded-full border border-line bg-surface">
        <Icon aria-hidden className="size-3.5 text-fg-muted" />
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="font-medium text-fg">{event.title}</span>
          <span className="text-xs text-fg-subtle">
            {humanize(event.kind)}
            {duration ? ` · ${duration} min` : ""}
          </span>
          <Tooltip content={formatDateTime(event.occurred_at)}>
            <span className="ml-auto text-xs whitespace-nowrap text-fg-subtle">{formatRelative(event.occurred_at)}</span>
          </Tooltip>
        </div>
        <div className="mt-0.5 text-xs text-fg-muted">{[event.actor?.name, event.prospect?.name, event.deal?.name].filter(Boolean).join(" · ")}</div>
        {event.body ? <p className="mt-2 rounded-lg bg-surface-raised px-3 py-2 text-sm whitespace-pre-line text-fg">{event.body}</p> : null}
      </div>
    </li>
  );
}

/** Calls, emails, LinkedIn touches, notes, stage changes and meetings across the account, newest first. */
export function AccountTimeline({ accountId }: { accountId: string }) {
  const timeline = useInfiniteQuery({
    queryKey: [...getGetAccountTimelineQueryKey(accountId), "infinite"],
    queryFn: ({ pageParam, signal }) =>
      getAccountTimeline(accountId, pageParam ? { cursor: pageParam } : undefined, { signal }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  if (timeline.isLoading) {
    return (
      <div className="flex flex-col gap-3 py-3">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-12 w-full" />
        ))}
      </div>
    );
  }
  if (timeline.error) {
    return (
      <ErrorState
        title="Couldn't load the timeline"
        action={<Button onClick={() => void timeline.refetch()}>Try again</Button>}
      />
    );
  }
  const events = timeline.data?.pages.flatMap((page) => page.items) ?? [];
  if (events.length === 0) {
    return <EmptyState title="No activity yet" description="Calls, emails, meetings and notes on this account show up here." />;
  }
  return (
    <div>
      <ul>
        {events.map((event) => (
          <EventRow key={event.id} event={event} />
        ))}
      </ul>
      {timeline.hasNextPage ? (
        <div className="py-3 text-center">
          <Button size="sm" loading={timeline.isFetchingNextPage} onClick={() => void timeline.fetchNextPage()}>
            Load older activity
          </Button>
        </div>
      ) : null}
    </div>
  );
}
