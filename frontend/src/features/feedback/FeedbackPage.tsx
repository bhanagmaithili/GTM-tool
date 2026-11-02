import { Lock, MessagesSquare } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useGetFeedback, useGetFeedbackSummary } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackItemStatus } from "@/shared/api/generated/model";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { FeedbackCard } from "./FeedbackCard";
import { STATUS_LABEL } from "./statuses";

const PAGE_SIZE = 50;
type Filter = FeedbackItemStatus | "all";
const isStatus = (value: string | null): value is FeedbackItemStatus => Boolean(value && value in STATUS_LABEL);

/** Everything people have said, newest first, for whoever the Feedback received rule names. Nobody else gets past the door. */
export default function FeedbackPage() {
  const now = useNow();
  const [params, setParams] = useSearchParams();
  const asked = params.get("status");
  const filter: Filter = isStatus(asked) ? asked : "all";
  const [offset, setOffset] = useState(0);
  const summary = useGetFeedbackSummary();
  const allowed = summary.data?.can_review === true;
  const list = useGetFeedback({ limit: PAGE_SIZE, offset, ...(filter === "all" ? {} : { status: filter }) }, { query: { enabled: allowed, refetchInterval: 60_000 } });
  const counts = list.data?.counts;
  const total = list.data?.total ?? 0;
  const options: { value: Filter; label: string }[] = [
    { value: "all", label: "All" },
    { value: "new", label: counts ? `New · ${counts.new}` : "New" },
    { value: "in_progress", label: counts ? `In progress · ${counts.in_progress}` : "In progress" },
    { value: "done", label: counts ? `Done · ${counts.done}` : "Done" },
  ];
  const pick = (next: Filter) => {
    setOffset(0);
    setParams(next === "all" ? {} : { status: next }, { replace: true });
  };

  if (summary.isSuccess && !allowed) {
    return (
      <Page>
        <EmptyState icon={Lock} title="This page isn't part of your account" description="If something's wrong or missing, use Give feedback in the sidebar. The right people will see it." className="m-auto" />
      </Page>
    );
  }
  return (
    <Page>
      <PageHeader
        title="Feedback"
        icon={
          <IconMark>
            <MessagesSquare />
          </IconMark>
        }
        description="What people have told us through Give feedback, newest first."
      />
      <div className="flex flex-col gap-3 px-4 pt-3 pb-6 md:px-6">
        <div className="max-w-full overflow-x-auto">
          <Segmented label="Show" options={options} value={filter} onChange={pick} />
        </div>
        {list.isError ? <ErrorState title="Feedback didn't load" description="Try again in a moment." /> : null}
        {summary.isLoading || (allowed && list.isLoading) ? (
          <div className="flex max-w-3xl flex-col gap-3">
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        ) : null}
        {list.data && !list.data.items.length ? <EmptyState icon={MessagesSquare} title={filter === "all" ? "Nothing yet" : `Nothing's ${STATUS_LABEL[filter].toLowerCase()}`} description="When someone uses Give feedback, it lands here." /> : null}
        <div className="flex max-w-3xl flex-col gap-3">
          {list.data?.items.map((item) => <FeedbackCard key={item.id} item={item} now={now} />)}
        </div>
        {total > PAGE_SIZE ? (
          <div className="flex max-w-3xl items-center justify-between gap-2 text-xs text-fg-muted">
            <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Newer
            </Button>
            <span>
              {offset + 1} to {Math.min(offset + PAGE_SIZE, total)} of {total}
            </span>
            <Button size="sm" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Older
            </Button>
          </div>
        ) : null}
      </div>
    </Page>
  );
}
