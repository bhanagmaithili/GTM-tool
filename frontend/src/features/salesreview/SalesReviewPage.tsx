import { useQueryClient } from "@tanstack/react-query";
import { CalendarRange } from "lucide-react";
import { useState } from "react";

import {
  useGetReview,
  useRememberWindow,
} from "@/shared/api/generated/sales-review/sales-review";
import {
  Card,
  CardBody,
  ErrorState,
  Segmented,
  Select,
  Skeleton,
} from "@/shared/ui";
import { formatDay } from "@/shared/lib/format";
import { LikelyDeals, SpeedSection } from "./DealsSection";
import { PipelinePerAe } from "./PipelineTable";
import { RepWeek } from "./RepWeek";
import { PastReviews } from "./PastReviews";
import { ReviewActions } from "./ReviewActions";

type Tab = "weekly" | "monthly";

/** The weekly sales review for Rakesh and John: each rep's week, then the deals most likely to close and how fast the pipeline moves. */
/** The browser's own time zone name, or nothing when it can't say (then the workspace's zone counts the days). */
function browserZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

export default function SalesReviewPage() {
  const [tab, setTab] = useState<Tab>("weekly");
  const [window, setWindow] = useState<string | undefined>(undefined);
  const tz = browserZone();
  const review = useGetReview(tab, { ...(window ? { window } : {}), ...(tz ? { tz } : {}) });
  const remember = useRememberWindow();
  const queryClient = useQueryClient();
  const data = review.data;

  const choose = (kind: string) => {
    setWindow(kind);
    remember.mutate(
      { tab, data: { kind } },
      {
        onSuccess: () =>
          void queryClient.invalidateQueries({
            queryKey: [`/api/v2/sales-review/${tab}/window`],
          }),
      },
    );
  };

  return (
    <section
      aria-label="Weekly sales review"
      className="flex flex-col gap-4 p-4 sm:p-6"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <CalendarRange aria-hidden className="size-5 text-fg-muted" /> Weekly
          sales review
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <ReviewActions />
          <Segmented
            label="View"
            options={[
              { value: "weekly", label: "Weekly" },
              { value: "monthly", label: "Monthly" },
            ]}
            value={tab}
            onChange={(next: Tab) => {
              setTab(next);
              setWindow(undefined);
            }}
          />
          {data ? (
            <Select
              aria-label="Window"
              value={data.window.kind}
              onChange={(event) => choose(event.target.value)}
              className="h-8 w-56"
            >
              {data.window.options.map(([kind, label]) => (
                <option key={kind} value={kind}>
                  {label}
                </option>
              ))}
            </Select>
          ) : null}
        </div>
      </header>
      {review.isLoading ? (
        <Skeleton className="h-96" />
      ) : review.error || !data ? (
        <ErrorState title="Couldn't load the review" />
      ) : (
        <>
          <p className="text-sm text-fg-muted">
            {data.window.label}: {formatDay(data.window.start)} to{" "}
            {formatDay(data.window.end)}, days counted in your time zone (
            {data.window.tz}). The numbers are the ones Analytics shows for the
            same days in that zone, and each opens its list.
          </p>
          <RepWeek
            from={data.window.start}
            to={data.window.end}
            tz={data.window.tz}
            targets={data.targets}
          />
          <LikelyDeals deals={data.likely} />
          <PipelinePerAe rows={data.pipeline} />
          <SpeedSection speed={data.speed} />
          <PastReviews />
          {data.notes.length ? (
            <Card>
              <CardBody>
                <ul className="list-disc pl-4 text-xs text-fg-muted">
                  {data.notes.map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
              </CardBody>
            </Card>
          ) : null}
        </>
      )}
    </section>
  );
}
