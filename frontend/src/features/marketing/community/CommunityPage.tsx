import { useQueryClient } from "@tanstack/react-query";
import { ExternalLink, MessagesSquare, Plus } from "lucide-react";
import { useState } from "react";

import { getGetCommunitySummaryQueryKey, getListCommunityCardsQueryKey, useGetCommunitySummary, useListCommunityCards, useSkipCommunityCard } from "@/shared/api/generated/community/community";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { AnsweredDialog } from "./AnsweredDialog";
import { platformLabel, STATUS } from "./cards";
import { NewCardDialog } from "./NewCardDialog";

const FILTERS = [
  { value: "new", label: "To answer" },
  { value: "answered", label: "Answered" },
  { value: "skipped", label: "Skipped" },
  { value: "all", label: "All" },
] as const;

const ownerLine = (card: { status: string; owner: { name: string } | null; answered_by: { name: string } | null }) =>
  card.status === "answered" ? `answered by ${card.answered_by?.name ?? card.owner?.name ?? "someone"}` : card.status === "skipped" ? `skipped (it was ${card.owner?.name ?? "nobody"}'s)` : card.owner ? `${card.owner.name} answers it` : "nobody answers it yet";

/** Questions seen in communities that someone should answer, Mark as answered with the link to the reply, and how many were answered each week. Nothing is posted from here. */
export function CommunityPage() {
  const queryClient = useQueryClient();
  const me = useMe().data;
  const team = useListTeamMembers({ query: { staleTime: 300_000 } }).data;
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("new");
  const [adding, setAdding] = useState(false);
  const [answering, setAnswering] = useState<string | null>(null);
  const cards = useListCommunityCards(filter === "all" ? {} : { status: filter }, { query: { staleTime: 30_000 } });
  const summary = useGetCommunitySummary({ weeks: 8 }, { query: { staleTime: 30_000 } });
  const skip = useSkipCommunityCard();
  const weeks = (summary.data?.weeks ?? []).filter((week, index) => index === 0 || week.answered > 0);

  const refresh = () => {
    for (const key of [getListCommunityCardsQueryKey(), getGetCommunitySummaryQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const skipCard = async (id: string) => {
    try {
      await skip.mutateAsync({ cardId: id, data: {} });
      toast.success("Skipped");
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
            <MessagesSquare />
          </IconMark>
        }
        title="Community"
        description="Questions people asked in communities that we should answer. Whoever answers gets a task; mark it answered with the link to the reply."
        actions={
          <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
            <Plus /> Add a card
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <section aria-label="Answered per week" className="rounded-lg border border-border bg-surface px-4 py-3">
          <p className="text-sm text-fg-muted">
            <span className="text-2xl font-semibold tabular-nums text-fg">{summary.data?.answered_this_week ?? 0}</span> answered this week
            {summary.data ? ` · ${summary.data.open} still to answer` : ""}
          </p>
          {weeks.length > 1 ? (
            <p className="mt-1 text-sm text-fg-muted">{"Earlier: " + weeks.slice(1).map((week) => `week of ${formatDate(week.week_start)}: ${week.answered}`).join(" · ")}</p>
          ) : null}
        </section>
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {cards.isLoading ? (
          <Skeleton className="h-48" />
        ) : cards.error || !cards.data ? (
          <ErrorState title="Couldn't load the cards" />
        ) : cards.data.length === 0 ? (
          <EmptyState title="Nothing here" description="Add a card when you spot a question worth answering in a community." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {cards.data.map((card) => {
              const status = STATUS[card.status] ?? { label: card.status, color: "gray" as const };
              return (
                <li key={card.id} className="flex flex-col gap-2 px-4 py-3">
                  <span className="flex flex-wrap items-center gap-2">
                    <Tag color="gray">{platformLabel(card.platform)}</Tag>
                    <Tag color={status.color}>{status.label}</Tag>
                    {card.account ? <span className="text-sm text-fg-muted">{card.account.name}</span> : null}
                  </span>
                  <span className="font-medium break-words">{card.question}</span>
                  <span className="text-sm text-fg-muted">
                    {card.asked_by_name ? `${card.asked_by_name} · ` : ""}Added {formatDate(card.created_at)} · {ownerLine(card)}
                  </span>
                  <a href={card.thread_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 self-start text-sm text-accent underline">
                    Open the thread <ExternalLink className="size-3.5" aria-hidden />
                  </a>
                  {card.suggested_reply ? <span className="rounded-md bg-surface-raised px-3 py-2 text-sm whitespace-pre-wrap break-words">Suggested reply: {card.suggested_reply}</span> : null}
                  {card.status === "answered" && card.answer_url ? (
                    <a href={card.answer_url} target="_blank" rel="noreferrer noopener" className="self-start text-sm text-accent underline break-all">
                      Our answer{card.answered_at ? `, ${formatDate(card.answered_at)}` : ""}
                    </a>
                  ) : null}
                  {card.status === "answered" && card.check_label ? (
                    <Tag color={card.check_status === "verified" ? "green" : card.check_status === "unverified" ? "red" : "gray"} data-testid="answer-check">
                      {card.check_label}
                    </Tag>
                  ) : null}
                  {card.status === "skipped" && card.skip_reason ? <span className="text-sm text-fg-muted">Skipped: {card.skip_reason}</span> : null}
                  {card.can_change ? (
                    <span className="flex flex-wrap gap-2">
                      <Button size="sm" variant="primary" onClick={() => setAnswering(card.id)}>
                        Mark as answered
                      </Button>
                      <Button size="sm" disabled={skip.isPending} onClick={() => void skipCard(card.id)}>
                        Skip
                      </Button>
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? <NewCardDialog team={team} meId={me?.id} onClose={() => setAdding(false)} /> : null}
      {answering ? (
        <AnsweredDialog
          cardId={answering}
          onClose={() => setAnswering(null)}
          onDone={() => {
            setAnswering(null);
            refresh();
          }}
        />
      ) : null}
    </Page>
  );
}

export default CommunityPage;
