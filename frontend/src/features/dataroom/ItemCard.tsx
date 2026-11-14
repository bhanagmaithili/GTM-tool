import { Pin } from "lucide-react";

import type { LibraryItem } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Badge, Tag } from "@/shared/ui";
import type { Labels } from "./filters";
import { ItemActions, type ItemHandlers } from "./ItemActions";
import { KINDS } from "./kinds";
import { Thumbnail } from "./Thumbnail";

/** One item: its picture, what it is, which deals it's for, who added it, and quick actions. */
export function ItemCard({ item, labels, now, on }: { item: LibraryItem; labels: Labels; now: Date; on: ItemHandlers }) {
  const kind = KINDS[item.kind];
  const KindIcon = kind.icon;
  return (
    <article className="group relative flex flex-col overflow-hidden rounded-lg border border-line bg-surface transition-colors focus-within:border-brand hover:border-fg-subtle">
      <button type="button" onClick={() => on.preview(item)} className="flex flex-1 flex-col text-left focus-visible:outline-none" aria-label={`Preview ${item.title}`}>
        <Thumbnail kind={item.kind} src={item.thumbnail_url} className="aspect-[2/1] w-full border-b border-line-subtle" />
        <div className="flex flex-1 flex-col gap-1.5 p-3">
          <div className="flex items-center gap-1.5 text-xs text-fg-muted">
            <KindIcon aria-hidden className="size-3.5 shrink-0" />
            <span className="truncate">
              {kind.label} · {labels.category(item.category)}
            </span>
            {item.pinned ? <Pin aria-label="Pinned" className="ml-auto size-3.5 shrink-0 text-brand-strong" /> : null}
          </div>
          <h3 className="line-clamp-2 text-sm font-medium text-fg">{item.title}</h3>
          {item.description ? <p className="line-clamp-2 text-xs text-fg-muted">{item.description}</p> : null}
          {item.internal || item.stages.length || item.scope !== "sales" ? (
            <div className="flex flex-wrap items-center gap-1 pt-0.5">
              {item.scope === "partner" ? <Badge tone="accent">Partnerships</Badge> : item.scope === "shared" ? <Badge tone="neutral">Both</Badge> : null}
              {item.internal ? <Badge tone="warning">Internal</Badge> : null}
              {item.stages.slice(0, 2).map((stage) => (
                <Tag key={stage} color="gray">
                  {labels.stage(stage)}
                </Tag>
              ))}
              {item.stages.length > 2 ? <span className="text-xs text-fg-subtle">+{item.stages.length - 2}</span> : null}
            </div>
          ) : null}
          <p className="mt-auto truncate pt-1 text-xs text-fg-subtle">
            {item.created_by ? `${item.created_by.name} · ` : ""}
            {formatRelative(item.created_at, now)}
            {item.uses ? ` · used ${item.uses} ${item.uses === 1 ? "time" : "times"}` : ""}
          </p>
        </div>
      </button>
      <ItemActions
        item={item}
        on={on}
        className="absolute top-2 right-2 flex gap-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 max-md:opacity-100"
      />
    </article>
  );
}
