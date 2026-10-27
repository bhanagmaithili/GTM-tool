import type { LibraryItem } from "@/shared/api/generated/model";
import { Skeleton } from "@/shared/ui";
import type { Labels } from "./filters";
import type { ItemHandlers } from "./ItemActions";
import { ItemCard } from "./ItemCard";

const GRID = "grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3";

export function ItemGrid({ items, labels, now, on }: { items: LibraryItem[]; labels: Labels; now: Date; on: ItemHandlers }) {
  return (
    <div className={GRID}>
      {items.map((item) => (
        <ItemCard key={item.id} item={item} labels={labels} now={now} on={on} />
      ))}
    </div>
  );
}

export function GridSkeleton() {
  return (
    <div className={GRID} aria-label="Loading the Data room">
      {Array.from({ length: 8 }, (_, index) => (
        <Skeleton key={index} className="h-64" />
      ))}
    </div>
  );
}
