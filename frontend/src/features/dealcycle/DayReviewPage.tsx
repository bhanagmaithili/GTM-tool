import { useQueryClient } from "@tanstack/react-query";
import { CalendarCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { EngagementChip } from "@/features/engagement/EngagementChip";
import { askDealUpdate, getGetDayReviewQueryKey, useGetDayReview } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { ReviewItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { workspaceOfPath } from "@/shared/session/workspace";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, toast } from "@/shared/ui";
import { SetOwner } from "./SetOwner";
import { waitingOnAnswer } from "./waitingOnAnswer";

function Items({ title, items, action }: { title: string; items: ReviewItem[]; action?: (item: ReviewItem) => ReactNode }) {
  if (!items.length) return null;
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold text-fg">
        {title} <span className="font-normal text-fg-muted tabular-nums">{items.length}</span>
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line text-sm">
        {items.map((item, index) => (
          <li key={`${item.deal_id}-${index}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <span className="min-w-0 flex-1 basis-56">
              <Link to={`/deals/${item.deal_id}?tab=cycle`} className="break-words font-medium text-fg hover:underline">
                {item.deal_name}
              </Link>
              <span className="block break-words text-xs text-fg-muted">
                {item.text}
                {item.owner ? `, ${item.owner.name}` : ""}
              </span>
            </span>
            {item.days ? <span className="text-xs text-fg-muted tabular-nums">{item.days} business days</span> : null}
            {action?.(item)}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Sales and Partnerships each have a day review (spec 46.8): who works in both switches here. */
function WorkspaceTabs() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const here = workspaceOfPath(useLocation().pathname) === "partner" ? "partner" : "sales";
  if (!me?.workspaces?.includes("partner")) return null;
  return (
    <Segmented
      label="Workspace"
      value={here}
      options={[{ value: "sales", label: "Sales" }, { value: "partner", label: "Partnerships" }]}
      onChange={(next) => navigate(next === "partner" ? "/partners/day-review" : "/day-review", { state: { workspace: next } })}
      className="self-start"
    />
  );
}

/** Every deal that needs a push, for Rakesh and John (spec 33.4). */
export default function DayReviewPage() {
  const queryClient = useQueryClient();
  const now = useNow();
  const query = useGetDayReview({ query: { refetchInterval: 120_000 } });
  const ask = async (dealId: string) => {
    try {
      await askDealUpdate(dealId);
      toast.success("Asked");
      void queryClient.invalidateQueries({ queryKey: getGetDayReviewQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go");
    }
  };
  const data = query.data;
  const nothing = data && !data.deals.length && !data.no_owner?.length && !data.escalations.length && !data.commitments.length && !data.decisions.length && !data.drafts.length;
  return (
    <Page>
      <PageHeader icon={<IconMark><CalendarCheck /></IconMark>} title="Day review" description="Deals that aren't Engaged, escalations, overdue commitments, pending decisions and old drafts." />
      <div className="flex flex-col gap-5 overflow-y-auto px-4 pt-4 pb-24 md:px-6">
        <WorkspaceTabs />
        {query.isLoading ? <Skeleton className="h-64" /> : null}
        {query.error ? <ErrorState title="The day review didn't load" description={isApiError(query.error) ? query.error.message : undefined} /> : null}
        {nothing ? <EmptyState title="Nothing needs a push today" /> : null}
        {data?.deals.length ? (
          <section aria-label="Deals that aren't Engaged" className="flex flex-col gap-2" data-tour="review-deals">
            <h2 className="text-sm font-semibold text-fg">
              Deals that aren't Engaged <span className="font-normal text-fg-muted tabular-nums">{data.deals.length}</span>
            </h2>
            <ul className="divide-y divide-line-subtle rounded-lg border border-line text-sm">
              {data.deals.map((row, index) => (
                <li key={row.deal_id} className="flex flex-wrap items-start justify-between gap-3 px-3 py-3">
                  <div className="flex min-w-0 flex-1 basis-64 flex-col gap-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <Link to={`/deals/${row.deal_id}?tab=cycle`} className="break-words font-medium text-fg hover:underline">
                        {row.deal_name}
                      </Link>
                      <EngagementChip engagement={row.engagement} now={now} />
                      <span className="text-xs text-fg-muted">
                        {row.stage_label}
                        {row.owner ? `, ${row.owner.name}` : ", no AE"}
                      </span>
                    </span>
                    {row.update_answer ? (
                      <p className="break-words text-xs text-fg">
                        {row.owner?.name ?? "The AE"} answered {formatRelative(row.update_answered_at, now)}: {row.update_answer}
                      </p>
                    ) : null}
                    {row.note?.stands ? <p className="break-words text-xs text-fg-muted">{String(row.note.stands)}</p> : null}
                    {row.note?.next_action ? <p className="break-words text-xs text-fg-muted">Next: {String(row.note.next_action)}</p> : null}
                    {row.flags.length ? <p className="break-words text-xs text-fg-muted">{row.flags.join("; ")}</p> : null}
                    <p className="text-xs text-fg-subtle">{row.last_activity_at ? `Last activity ${formatRelative(row.last_activity_at)}` : "No activity on record"}</p>
                  </div>
                  {row.owner ? (
                    <Button size="sm" disabled={waitingOnAnswer(row.update_asked_at, row.update_answered_at, now)} data-tour={`review-ask-${index}`} onClick={() => void ask(row.deal_id)}>
                      {waitingOnAnswer(row.update_asked_at, row.update_answered_at, now) ? `Asked ${formatRelative(row.update_asked_at, now)}` : row.update_asked_at ? "Ask again" : "Ask AE for update"}
                    </Button>
                  ) : (
                    <SetOwner dealId={row.deal_id} dealName={row.deal_name} />
                  )}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {data ? (
          <>
            <Items title="Live deals with no owner" items={data.no_owner ?? []} action={(item) => <SetOwner dealId={item.deal_id} dealName={item.deal_name} quiet />} />
            <Items title="Escalations open" items={data.escalations} />
            <Items title="Overdue commitments" items={data.commitments} />
            <Items title="Qualified decisions pending" items={data.decisions} />
            <Items title="Drafts waiting over 24 hours" items={data.drafts} />
          </>
        ) : null}
      </div>
    </Page>
  );
}
