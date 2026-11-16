import { CalendarCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { Card, CardBody, ErrorState, Segmented, Skeleton } from "@/shared/ui";
import { formatDay } from "@/shared/lib/format";
import { ChannelCard } from "./ChannelCard";
import { PastChannelReviews } from "./PastChannelReviews";
import { ReviewNotes } from "./ReviewNotes";
import { useChannelReview, type Tab, type Which } from "./api";

const TABS: Tab[] = ["weekly", "monthly"];

/** The Friday weekly review and the monthly cadence review, from one page: each channel owner's channels. Read-only; looking changes nothing. */
export default function ChannelReviewPage() {
  const params = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  const tab: Tab = params.tab === "monthly" ? "monthly" : "weekly";
  const [which, setWhich] = useState<Which>("this");
  const review = useChannelReview(tab, which);
  const data = review.data;
  const noun = tab === "weekly" ? "week" : "month";

  return (
    <section aria-label="Channel review" className="flex flex-col gap-4 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <CalendarCheck aria-hidden className="size-5 text-fg-muted" /> Channel review
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <Segmented
            aria-label="Review"
            value={tab}
            onChange={(next) => navigate(`/marketing/review/${next}`)}
            options={TABS.map((t) => ({ value: t, label: t === "weekly" ? "Weekly" : "Monthly" }))}
          />
          <Segmented
            aria-label="Period"
            value={which}
            onChange={(next) => setWhich(next as Which)}
            options={[{ value: "this", label: `This ${noun}` }, { value: "last", label: `Last ${noun}` }]}
          />
        </div>
      </header>
      {review.isError ? <ErrorState title="The review didn't load" onRetry={() => void review.refetch()} /> : null}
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
          <ReviewNotes review={data} tab={tab} which={which} />
          <PastChannelReviews />
        </>
      ) : null}
    </section>
  );
}
