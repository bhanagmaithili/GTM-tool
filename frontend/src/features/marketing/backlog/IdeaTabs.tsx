import { useState } from "react";

import { EmptyState, ErrorState, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { type BacklogChannel, type BacklogItem, useBacklogItems } from "./backlogApi";
import { type IdeaTab } from "./backlog";
import { IdeaCard } from "./IdeaCard";
import { ItemDialog } from "./ItemDialog";
import { UpNextList } from "./UpNextList";

function List({ items, loading, failed, empty, children }: { items: BacklogItem[] | undefined; loading: boolean; failed: boolean; empty: string; children: (items: BacklogItem[]) => React.ReactNode }) {
  if (loading) return <Skeleton className="h-40" />;
  if (failed || !items) return <ErrorState title="Couldn't load the ideas" />;
  if (items.length === 0) return <EmptyState title={empty} description="Nothing here at the moment." />;
  return <>{children(items)}</>;
}

/** The channel's ideas in three tabs: To review, Up next (ordered) and Used & rejected. `canAct` is false for a channel the viewer only reads. */
export function IdeaTabs({ channel, canAct, initialTab }: { channel: BacklogChannel; canAct: boolean; initialTab?: IdeaTab }) {
  const [tab, setTab] = useState<string>(initialTab ?? "review");
  const [open, setOpen] = useState<string | null>(null);
  const review = useBacklogItems(channel.id, "suggested");
  const scheduled = useBacklogItems(channel.id, "scheduled");
  const accepted = useBacklogItems(channel.id, "accepted");
  const done = useBacklogItems(tab === "used" ? channel.id : null, "done");
  const rejected = useBacklogItems(tab === "used" ? channel.id : null, "rejected");
  const next = scheduled.data && accepted.data ? [...scheduled.data, ...accepted.data] : undefined;
  const used = done.data && rejected.data ? [...done.data, ...rejected.data].sort((a, b) => b.updated_at.localeCompare(a.updated_at)) : undefined;
  const counters = channel.counters;

  return (
    <Tabs value={tab} onValueChange={setTab}>
      <TabsList aria-label="Ideas">
        <TabsTrigger value="review">To review ({counters.suggested})</TabsTrigger>
        <TabsTrigger value="next">Up next ({counters.accepted + counters.scheduled})</TabsTrigger>
        <TabsTrigger value="used">Used &amp; rejected ({counters.done + counters.rejected})</TabsTrigger>
      </TabsList>
      <TabsContent value="review" className="mt-4">
        <List items={review.data} loading={review.isLoading} failed={Boolean(review.error)} empty="Nothing to review">
          {(items) => (
            <ul className="flex flex-col gap-3">
              {items.map((item) => (
                <li key={item.id}>
                  <IdeaCard item={item} mode="review" canAct={canAct} onOpen={() => setOpen(item.id)} />
                </li>
              ))}
            </ul>
          )}
        </List>
      </TabsContent>
      <TabsContent value="next" className="mt-4">
        <List items={next} loading={scheduled.isLoading || accepted.isLoading} failed={Boolean(scheduled.error || accepted.error)} empty="Nothing up next">
          {(items) => <UpNextList items={items} canAct={canAct} onOpen={setOpen} />}
        </List>
      </TabsContent>
      <TabsContent value="used" className="mt-4">
        <List items={used} loading={done.isLoading || rejected.isLoading} failed={Boolean(done.error || rejected.error)} empty="Nothing used or rejected yet">
          {(items) => (
            <ul className="flex flex-col gap-3">
              {items.map((item) => (
                <li key={item.id}>
                  <IdeaCard item={item} mode="used" canAct={canAct} onOpen={() => setOpen(item.id)} />
                </li>
              ))}
            </ul>
          )}
        </List>
      </TabsContent>
      {open ? <ItemDialog id={open} onClose={() => setOpen(null)} /> : null}
    </Tabs>
  );
}
