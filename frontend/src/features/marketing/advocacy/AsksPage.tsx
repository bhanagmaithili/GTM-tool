import { useQueryClient } from "@tanstack/react-query";
import { HeartHandshake, Plus } from "lucide-react";
import { useState } from "react";

import { getGetAskReportQueryKey, getListAdvocacyAsksQueryKey, useGetAskReport, useListAdvocacyAsks, useRecordAskOutcome } from "@/shared/api/generated/advocacy/advocacy";
import { formatDate } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { AdvocacyRules } from "../permissions/AdvocacyRules";
import { kindLabel, NEXT, STATUS } from "./asks";
import { NewAskDialog } from "./NewAskDialog";
import { ReviewAskSettings } from "./ReviewAskSettings";
import { ReviewAsksPanel } from "./ReviewAsksPanel";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "asked", label: "Open" },
  { value: "agreed", label: "Agreed" },
  { value: "declined", label: "Declined" },
] as const;

const OUTCOME_COLUMNS = [
  { key: "asked", label: "Asked" },
  { key: "agreed", label: "Agreed" },
  { key: "done", label: "Done" },
  { key: "declined", label: "Declined" },
  { key: "no_response", label: "No answer" },
  { key: "still_open", label: "Still open" },
] as const;

/** Asks made to customers (a review, a case study, a reference), how each ended, the cool-down rule, and the weekly outcome report. Nothing is sent from here. */
export function AsksPage() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [adding, setAdding] = useState(false);
  const asks = useListAdvocacyAsks(filter === "all" ? {} : { status: filter }, { query: { staleTime: 60_000 } });
  const report = useGetAskReport({ weeks: 8 }, { query: { staleTime: 60_000 } });
  const record = useRecordAskOutcome();
  // Weeks with nothing in them are left out, except this week, so the table shows what happened rather than a column of zeros.
  const weeks = (report.data?.weeks ?? []).filter((week, index) => index === 0 || week.asked > 0);

  const refresh = () => {
    for (const key of [getListAdvocacyAsksQueryKey(), getGetAskReportQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const move = async (id: string, status: "agreed" | "declined" | "no_response" | "done") => {
    try {
      await record.mutateAsync({ askId: id, data: { status } });
      toast.success("Recorded");
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <HeartHandshake />
          </IconMark>
        }
        title="Advocacy asks"
        description="Who we asked for a review, a case study or a reference, and how it ended. A customer isn't asked again inside the cool-down."
        actions={
          <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
            <Plus /> Log an ask
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <AdvocacyRules rule="cooldown" />
        <ReviewAsksPanel />
        <ReviewAskSettings />
        <section aria-label="Weekly outcomes" className="rounded-lg border border-border bg-surface">
          <h2 className="px-4 pt-3 text-sm font-medium">Asks per week and how they ended</h2>
          {weeks.length === 0 ? (
            <p className="px-4 py-3 text-sm text-fg-muted">No asks in the last 8 weeks.</p>
          ) : (
            <>
              <table className="hidden w-full text-sm sm:table">
                <thead className="text-left text-fg-muted">
                  <tr>
                    <th className="px-4 py-2 font-normal">Week of</th>
                    {OUTCOME_COLUMNS.map((column) => (
                      <th key={column.key} className="px-2 py-2 font-normal">
                        {column.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {weeks.map((week) => (
                    <tr key={week.week_start} className="border-t border-line-subtle tabular-nums">
                      <td className="px-4 py-2">{formatDate(week.week_start)}</td>
                      {OUTCOME_COLUMNS.map((column) => (
                        <td key={column.key} className="px-2 py-2">
                          {week[column.key]}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              <ul className="flex flex-col divide-y divide-line-subtle sm:hidden">
                {weeks.map((week) => (
                  <li key={week.week_start} className="flex flex-col gap-0.5 px-4 py-3 text-sm">
                    <span className="font-medium">
                      Week of {formatDate(week.week_start)}: {week.asked} asked
                    </span>
                    <span className="text-fg-muted">{OUTCOME_COLUMNS.filter((column) => column.key !== "asked").map((column) => `${week[column.key]} ${column.label.toLowerCase()}`).join(" · ")}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {asks.isLoading ? (
          <Skeleton className="h-48" />
        ) : asks.error || !asks.data ? (
          <ErrorState title="Couldn't load the asks" />
        ) : asks.data.length === 0 ? (
          <EmptyState title="No asks yet" description="Log an ask when you make one, so the next person sees it." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {asks.data.map((ask) => {
              const status = STATUS[ask.status] ?? { label: ask.status, color: "gray" as const };
              return (
                <li key={ask.id} className="flex flex-col gap-2 px-4 py-3">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{ask.account.name}</span>
                    <Tag color="gray">{kindLabel(ask.kind)}</Tag>
                    <Tag color={status.color}>{status.label}</Tag>
                  </span>
                  <span className="text-sm text-fg-muted">
                    Asked {formatDate(ask.asked_on)} by {ask.asked_by?.name ?? "someone"}
                    {ask.contact_name ? ` · ${ask.contact_name}` : ""}
                    {ask.next_ask_allowed_on ? ` · next ask allowed ${formatDate(ask.next_ask_allowed_on)}` : ""}
                  </span>
                  {ask.note ? <span className="text-sm">{ask.note}</span> : null}
                  {ask.outcome_note ? <span className="text-sm text-fg-muted">Outcome: {ask.outcome_note}</span> : null}
                  {ask.can_record ? (
                    <span className="flex flex-wrap gap-2">
                      {(NEXT[ask.status] ?? []).map((next) => (
                        <Button key={next.value} size="sm" disabled={record.isPending} onClick={() => void move(ask.id, next.value)}>
                          {next.label}
                        </Button>
                      ))}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? (
        <NewAskDialog
          onClose={() => setAdding(false)}
          onMade={() => {
            setAdding(false);
            refresh();
          }}
        />
      ) : null}
    </Page>
  );
}

export default AsksPage;
