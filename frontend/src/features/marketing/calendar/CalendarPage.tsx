import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";

import type { MarketingCalendarItem } from "@/shared/api/generated/model";
import { getListMarketingBriefsQueryKey, useCreateMarketingBrief, useMakeMarketingBriefTask } from "@/shared/api/generated/marketing-briefs/marketing-briefs";
import { getGetMarketingCalendarQueryKey, useGetMarketingCalendar } from "@/shared/api/generated/marketing-briefs/marketing-briefs";
import { Button, Card, CardHeader, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, toast } from "@/shared/ui";
import { BriefForm } from "./BriefForm";
import { BudgetPanel } from "./BudgetPanel";
import { CampaignsPanel } from "./CampaignsPanel";
import { GapListPanel } from "./GapListPanel";
import { isoDay, parseDay, step, titleFor, windowFor, type CalendarView } from "./range";

const KIND_LABEL: Record<MarketingCalendarItem["kind"], string> = { brief: "Brief", planned_asset: "Planned asset", posted_asset: "Posted" };

/** The Marketing content calendar: briefs and planned assets on their due date, posted assets on the day they went live. A list by day, month or week; no dragging. */
export default function CalendarPage() {
  const [view, setView] = useState<CalendarView>("month");
  const [anchor, setAnchor] = useState(() => isoDay(new Date()));
  const [adding, setAdding] = useState(false);
  const range = useMemo(() => windowFor(view, anchor), [view, anchor]);
  const query = useGetMarketingCalendar(range, { query: { retry: false } });
  const create = useCreateMarketingBrief();
  const makeTask = useMakeMarketingBriefTask();
  const queryClient = useQueryClient();

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: getGetMarketingCalendarQueryKey() });
    await queryClient.invalidateQueries({ queryKey: getListMarketingBriefsQueryKey() });
  };
  const days = useMemo(() => {
    const map = new Map<string, MarketingCalendarItem[]>();
    for (const item of query.data?.items ?? []) map.set(item.on, [...(map.get(item.on) ?? []), item]);
    return [...map.entries()];
  }, [query.data]);

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <CalendarDays />
          </IconMark>
        }
        title="Calendar"
        description="What Marketing plans to make and what went live. Nothing here sends anything."
        actions={
          <Button size="sm" variant="primary" onClick={() => setAdding((on) => !on)}>
            {adding ? "Cancel" : "Add brief"}
          </Button>
        }
      />
      <Card className="min-w-0">
        <CardHeader title={titleFor(view, anchor)} />
        <div className="flex flex-wrap items-center gap-1 border-b border-line-subtle px-4 py-2">
          <Button size="sm" variant="ghost" aria-label="Previous" onClick={() => setAnchor(step(view, anchor, -1))}>
            <ChevronLeft />
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAnchor(isoDay(new Date()))}>
            Today
          </Button>
          <Button size="sm" variant="ghost" aria-label="Next" onClick={() => setAnchor(step(view, anchor, 1))}>
            <ChevronRight />
          </Button>
          <span className="ml-auto flex gap-1">
            <Button size="sm" variant={view === "month" ? "secondary" : "ghost"} aria-pressed={view === "month"} onClick={() => setView("month")}>
              Month
            </Button>
            <Button size="sm" variant={view === "week" ? "secondary" : "ghost"} aria-pressed={view === "week"} onClick={() => setView("week")}>
              Week
            </Button>
          </span>
        </div>
        {adding ? (
          <BriefForm
            day={anchor}
            saving={create.isPending}
            onCancel={() => setAdding(false)}
            onSave={async (body) => {
              try {
                await create.mutateAsync({ data: body });
                await refresh();
                setAdding(false);
              } catch {
                toast.error("Couldn't save the brief. Check the title and the date.");
              }
            }}
          />
        ) : null}
        {query.isError ? (
          <ErrorState title="The calendar is for the marketing team" description="Ask an admin if you need access." />
        ) : query.isLoading ? (
          <Skeleton className="m-4 h-24" />
        ) : !days.length ? (
          <EmptyState title="Nothing planned in this window" description="Add a brief to plan a piece, or move to another month." />
        ) : (
          <ul className="divide-y divide-line-subtle">
            {days.map(([day, items]) => (
              <li key={day} className="grid gap-2 px-4 py-3 md:grid-cols-[9rem_1fr]">
                <div className="text-sm font-medium text-fg">{parseDay(day).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}</div>
                <ul className="space-y-2">
                  {items.map((item) => (
                    <li key={`${item.kind}-${item.brief_id ?? item.asset_id}`} className="flex flex-wrap items-center gap-2 text-sm">
                      <span className="rounded-full border border-line-subtle px-2 py-0.5 text-xs text-fg-muted">{KIND_LABEL[item.kind]}</span>
                      <span className="min-w-[12rem] flex-1 break-words text-fg">
                        {item.url ? (
                          <a href={item.url} className="underline" target="_blank" rel="noreferrer">
                            {item.title}
                          </a>
                        ) : (
                          item.title
                        )}
                      </span>
                      <span className="basis-full text-xs text-fg-muted md:basis-auto">{[item.program, item.channel, item.status.replace("_", " ")].filter(Boolean).join(" · ")}</span>
                      {item.brief_id ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={makeTask.isPending}
                          onClick={async () => {
                            try {
                              await makeTask.mutateAsync({ briefId: item.brief_id! });
                              toast.success("Task added to the owner's list.");
                              await refresh();
                            } catch {
                              toast.error("This brief already has a task, or couldn't be turned into one.");
                            }
                          }}
                        >
                          Make task
                        </Button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
        {query.data?.undated ? <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">{query.data.undated} brief{query.data.undated === 1 ? "" : "s"} with no due date are not on the calendar.</p> : null}
      </Card>
      <GapListPanel />
      <CampaignsPanel />
      <BudgetPanel />
    </Page>
  );
}
