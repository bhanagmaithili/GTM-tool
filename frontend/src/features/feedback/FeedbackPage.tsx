import { Lock, MessagesSquare } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useGetFeedback, useGetFeedbackSummary } from "@/shared/api/generated/feedback/feedback";
import type { GetFeedbackTab } from "@/shared/api/generated/model";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tabs, TabsList, TabsTrigger } from "@/shared/ui";
import { FeedbackCard } from "./FeedbackCard";
import { TABS } from "./statuses";

const PAGE_SIZE = 50;
const EMPTY: Record<GetFeedbackTab, string> = {
  review: "Nothing to review. When someone uses Give feedback, it lands here.",
  roadmap: "Nothing on the roadmap yet.",
  ready: "Nothing waiting for approval or being built.",
  live: "Nothing's gone live from here yet.",
  closed: "Nothing's been ignored or folded into another task.",
};

/** Every piece of feedback on its way from Review to Live, for the people named in Settings → Feedback. Nobody else gets past the door. */
export default function FeedbackPage() {
  const now = useNow();
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab") as GetFeedbackTab | null;
  const tab: GetFeedbackTab = TABS.some((option) => option.key === asked) && asked ? asked : "review";
  const [offset, setOffset] = useState(0);
  const summary = useGetFeedbackSummary();
  const access = summary.data;
  const list = useGetFeedback({ tab, limit: PAGE_SIZE, offset }, { query: { enabled: access?.can_see === true, refetchInterval: 60_000 } });
  const counts = list.data?.counts;
  const total = list.data?.total ?? 0;
  const pick = (next: string) => {
    setOffset(0);
    setParams(next === "review" ? {} : { tab: next }, { replace: true });
  };

  if (summary.isSuccess && !access?.can_see) {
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
        description="What people have told us, what should be done about it, and where it's got to. Nothing goes to development without an approver's click."
      />
      <div className="flex flex-col gap-3 px-4 pb-6 md:px-6">
        <Tabs value={tab} onValueChange={pick}>
          <TabsList aria-label="Where it's got to" className="-mx-4 px-4 md:-mx-6 md:px-6">
            {TABS.map((option) => (
              <TabsTrigger key={option.key} value={option.key}>
                {option.label} {counts ? <span className="text-fg-subtle tabular-nums">{counts[option.key]}</span> : null}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        {list.isError ? <ErrorState title="Feedback didn't load" description="Try again in a moment." /> : null}
        {summary.isLoading || (access?.can_see && list.isLoading) ? (
          <div className="flex max-w-3xl flex-col gap-3">
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        ) : null}
        {list.data && !list.data.items.length ? <EmptyState icon={MessagesSquare} title="Nothing here" description={EMPTY[tab]} /> : null}
        {access ? (
          <div className="flex max-w-3xl flex-col gap-3">
            {list.data?.items.map((item) => <FeedbackCard key={item.id} item={item} access={access} now={now} />)}
          </div>
        ) : null}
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
