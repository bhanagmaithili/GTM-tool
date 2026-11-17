import { EmptyState } from "@/shared/ui";
import type { BacklogItem } from "./backlogApi";
import { IdeaCard } from "./IdeaCard";

/** The ideas waiting for the channel's next runs, in order. Scheduled ones (already on a run) come first and stay put; the first Accepted idea feeds the next run. */
export function UpNextList({ items, canAct, onOpen }: { items: BacklogItem[]; canAct: boolean; onOpen: (id: string) => void }) {
  if (items.length === 0) return <EmptyState title="Nothing up next" description="Accept an idea or add your own: the top idea here is the theme of the channel's next run." />;
  const firstWaiting = items.find((i) => i.status === "accepted")?.id;
  return (
    <ol className="flex flex-col gap-3" aria-label="Up next, in order">
      {items.map((item) => (
        <li key={item.id}>
          <IdeaCard item={item} mode="next" canAct={canAct} first={item.id === firstWaiting} onOpen={() => onOpen(item.id)} />
        </li>
      ))}
    </ol>
  );
}
