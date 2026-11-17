import { CalendarCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { Button, Card, CardBody, ErrorState, Segmented, Skeleton, toast } from "@/shared/ui";
import { formatDay } from "@/shared/lib/format";
import { ChannelCard } from "./ChannelCard";
import { PastChannelReviews } from "./PastChannelReviews";
import { ReviewNotes } from "./ReviewNotes";
import { useChannelReview, useStartReviews, type MarketingReviewStarted, type Tab, type Which } from "./api";

const TABS: Tab[] = ["weekly", "monthly"];

function startedText(r: MarketingReviewStarted): string {
  if (!r.made) return r.already_running ? "Every owner already has the weekly and monthly review open." : "No channel owner to start reviews for yet.";
  return `Started ${r.made} review task${r.made === 1 ? "" : "s"} for ${r.owners} owner${r.owners === 1 ? "" : "s"}${r.skipped_no_owner ? `; ${r.skipped_no_owner} channel${r.skipped_no_owner === 1 ? " has" : "s have"} no owner yet` : ""}.`;
}

/** The Friday weekly review and the monthly cadence review, from one page: each channel owner's channels. Read-only; looking changes nothing. */
export default function ChannelReviewPage() {
  const params = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  const tab: Tab = params.tab === "monthly" ? "monthly" : "weekly";
  const [which, setWhich] = useState<Which>("this");
  const review = useChannelReview(tab, which);
  const data = review.data;
  const noun = tab === "weekly" ? "week" : "month";
  const start = useStartReviews();

  return (
    <section aria-label="Channel review" className="flex flex-col gap-4 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <CalendarCheck aria-hidden className="size-5 text-fg-muted" /> Channel review
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          {data?.can_edit !== false ? (
            <Button size="sm" variant="secondary" disabled={start.isPending} onClick={() => start.mutate(undefined, { onSuccess: (r) => toast.success(startedText(r)), onError: () => toast.error("The reviews were not started. Try again.") })}>
              Start weekly reviews
            </Button>
          ) : null}
          <Segmented
            label="Review"
            value={tab}
            onChange={(next) => navigate(`/marketing/review/${next}`)}
            options={TABS.map((t) => ({ value: t, label: t === "weekly" ? "Weekly" : "Monthly" }))}
          />
          <Segmented
            label="Period"
            value={which}
            onChange={(next) => setWhich(next as Which)}
            options={[{ value: "this", label: `This ${noun}` }, { value: "last", label: `Last ${noun}` }]}
          />
        </div>
      </header>
      {review.isError ? <ErrorState title="The review didn't load" action={<Button size="sm" variant="secondary" onClick={() => void review.refetch()}>Try again</Button>} /> : null}
      {review.isLoading ? <Skeleton className="h-40 w-full" /> : null}
      {data ? (
        <>
          <p className="text-sm text-fg-muted">
            {data.label} ({formatDay(data.window_start)} to {formatDay(data.window_end)}). Results are read from the Control panel with the time they were last read; sections
            that wait on the intelligence agent say Not available yet.
          </p>
          {data.owners.length ? (
            data.owners.map((o) => (
              <Card key={o.owner?.id ?? "none"}>
                <CardBody>
                  <h2 className="mb-2 text-base font-semibold text-fg">{o.owner ? o.owner.name : "No owner yet"}</h2>
                  <div className="grid gap-3 lg:grid-cols-2">
                    {o.channels.map((c) => <ChannelCard key={c.channel_id} channel={c} />)}
                  </div>
                </CardBody>
              </Card>
            ))
          ) : (
            <p className="text-sm text-fg-muted">No channels are set up yet.</p>
          )}
          {data.can_edit ? (
            <>
              <ReviewNotes review={data} tab={tab} which={which} />
              <PastChannelReviews />
            </>
          ) : (
            <p className="text-sm text-fg-muted">This is your own channels, read-only. The notes and the other owners are for the marketing admins.</p>
          )}
        </>
      ) : null}
    </section>
  );
}
