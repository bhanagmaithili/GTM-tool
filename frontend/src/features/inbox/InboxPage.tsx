import { useQueryClient } from "@tanstack/react-query";
import { Inbox } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import type { InboxItem } from "@/shared/api/generated/model";
import { getGetInboxCountsQueryKey, getGetInboxQueryKey, useGetInbox, useReadEverything } from "@/shared/api/generated/inbox/inbox";
import { useNow } from "@/shared/lib/useNow";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { InboxItemRow } from "./InboxItemRow";
import { useInboxActions } from "./useInboxActions";

type Box = "action" | "updates" | "done";
const BOXES: Box[] = ["action", "updates", "done"];
const RECORD_PATH = { deal: "/deals/", prospect: "/prospects/", account: "/accounts/", meeting: "/meetings/" } as const;
const RECORD_LABEL = { deal: "Deal", prospect: "Prospect", account: "Account", meeting: "Meeting" } as const;

function groups(items: InboxItem[]): { key: string; title: string; link: string | null; items: InboxItem[] }[] {
  const out = new Map<string, { key: string; title: string; link: string | null; items: InboxItem[] }>();
  for (const item of items) {
    const r = item.record;
    const key = r ? `${r.type}:${r.id}` : "other";
    if (!out.has(key)) {
      out.set(key, { key, title: r ? `${RECORD_LABEL[r.type]} · ${r.name ?? "Untitled"}` : "Other", link: r ? `${RECORD_PATH[r.type]}${r.id}` : null, items: [] });
    }
    out.get(key)?.items.push(item);
  }
  return [...out.values()];
}

/** Everything the CRM has told you, in one place: what needs you (urgent first), the news, and what you've dealt with. */
export function InboxPage() {
  const now = useNow();
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const box: Box = BOXES.includes(params.get("box") as Box) ? (params.get("box") as Box) : "action";
  const inbox = useGetInbox({ box }, { query: { refetchInterval: 60_000 } });
  const readAll = useReadEverything();
  const actions = useInboxActions();
  const counts = inbox.data?.counts;
  const items = inbox.data?.items ?? [];
  // The answer is the new counts: the bell shows them straight away, and every inbox list (the bell's too) reloads.
  const markAllRead = () =>
    readAll.mutate(
      { params: { box: "updates" } },
      {
        onSuccess: (next) => {
          queryClient.setQueryData(getGetInboxCountsQueryKey(), next);
          void queryClient.invalidateQueries({ queryKey: getGetInboxQueryKey() });
        },
      },
    );

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Inbox />
          </IconMark>
        }
        title="Inbox"
        description="Reminders and alerts from the CRM. Snooze what can wait; mark done what you've handled."
        actions={
          box === "updates" && counts?.updates ? (
            <Button size="sm" variant="ghost" loading={readAll.isPending} onClick={markAllRead}>
              Mark all read
            </Button>
          ) : undefined
        }
      />
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-5 md:px-6">
        <Segmented
          label="Inbox"
          options={[
            { value: "action", label: `Needs action${counts?.action ? ` · ${counts.action}` : ""}` },
            { value: "updates", label: `Updates${counts?.updates ? ` · ${counts.updates}` : ""}` },
            { value: "done", label: "Done" },
          ]}
          value={box}
          onChange={(next) => setParams(next === "action" ? {} : { box: next }, { replace: true })}
        />
        {counts?.snoozed && box !== "done" ? <p className="text-xs text-fg-muted">{counts.snoozed} snoozed, coming back later.</p> : null}
        {counts?.other_workspace ? (
          <p data-tour="inbox-other-workspace" className="text-xs text-fg-muted">{counts.other_workspace} more waiting in your other workspace. Switch workspace to see them.</p>
        ) : null}
        {box === "action" ? (
          <p className="text-xs text-fg-muted">
            These are on <Link to="/my-day" className="text-accent hover:underline">My day</Link> too. Anything left for two weeks expires
            {counts?.expired ? ` (${counts.expired} so far)` : ""}, since by then the record shows what's current.
          </p>
        ) : null}
        {inbox.isLoading ? (
          <Skeleton className="h-64" />
        ) : inbox.error ? (
          <ErrorState title="The inbox didn't load" action={<Button onClick={() => void inbox.refetch()}>Try again</Button>} />
        ) : !items.length ? (
          <EmptyState
            icon={Inbox}
            title={box === "action" ? "Nothing needs you right now" : box === "updates" ? "No news" : "Nothing done yet"}
            description={box === "action" ? "Reminders and alerts land here. The Head of Sales chooses which alerts go out in Settings → Alerts." : undefined}
          />
        ) : (
          groups(items).map((group) => (
            <Card key={group.key}>
              <CardHeader
                title={
                  group.link ? (
                    <Link to={group.link} className="hover:underline">
                      {group.title}
                    </Link>
                  ) : (
                    group.title
                  )
                }
              />
              <CardBody>
                <ul className="flex flex-col divide-y divide-line-subtle">
                  {group.items.map((item) => (
                    <InboxItemRow key={item.id} item={item} actions={actions} now={now} />
                  ))}
                </ul>
              </CardBody>
            </Card>
          ))
        )}
      </div>
    </Page>
  );
}

export default InboxPage;
