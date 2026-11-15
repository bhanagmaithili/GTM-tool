import { Copy, ExternalLink, Pencil, Pin, PinOff, Trash2 } from "lucide-react";

import type { LibraryItem } from "@/shared/api/generated/model";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, KeyValue, Tag } from "@/shared/ui";
import type { Labels } from "./filters";
import type { ItemHandlers } from "./ItemActions";
import { KINDS } from "./kinds";

/** The item as large as the screen allows, beside what it's for and what to do with it. */
export function ItemPreview({ item, labels, now, on, onClose }: { item: LibraryItem; labels: Labels; now: Date; on: ItemHandlers; onClose: () => void }) {
  const kind = KINDS[item.kind];
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={item.title}
      description={`${kind.label} · ${labels.category(item.category)}`}
      className="max-h-[94vh] w-[min(78rem,calc(100vw-1rem))]"
      footer={
        <>
          {on.remove ? (
            <Button variant="ghost" className="mr-auto text-danger" onClick={() => on.remove?.(item)}>
              <Trash2 /> <span className="max-sm:hidden">Remove</span>
            </Button>
          ) : null}
          {on.edit ? (
            <Button onClick={() => on.edit?.(item)}>
              <Pencil /> Edit
            </Button>
          ) : null}
          <Button onClick={() => on.copy(item)}>
            <Copy /> Copy link
          </Button>
          <Button variant="primary" onClick={() => on.open(item)}>
            <ExternalLink /> Open
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 lg:flex-row">
        <div className="min-w-0 flex-1">
          {item.preview_url ? (
            <>
              <iframe
                key={item.id}
                src={item.preview_url}
                title={item.title}
                className="h-[min(66vh,46rem)] w-full rounded-md border border-line bg-surface-raised max-sm:h-[52vh]"
                sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-forms allow-presentation"
                allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
                allowFullScreen
                referrerPolicy="strict-origin-when-cross-origin"
              />
              <p className="mt-1.5 text-xs text-fg-subtle">Blank? Drive shows a file only to people it's shared with, and some sites don't allow previews. Open it in a new tab.</p>
            </>
          ) : (
            <EmptyState title="This link can't be previewed" description="Open it in a new tab instead." className="rounded-md border border-line" />
          )}
        </div>
        <aside aria-label="About this item" className="flex w-full shrink-0 flex-col gap-3 lg:w-72">
          <p className={item.description ? "text-sm text-fg" : "text-sm text-fg-subtle"}>
            {item.description || "No description yet. Edit to say what it's for and when to send it."}
          </p>
          {item.internal ? (
            <p className="rounded-md bg-warning-soft px-2.5 py-2 text-xs text-fg">
              <span className="font-medium">Internal.</span> Keep it inside Beacon: Zippy leaves it out of anything for a customer.
            </p>
          ) : null}
          <dl className="flex flex-col">
            <KeyValue label="For deals at">
              {item.stages.length ? (
                <span className="flex flex-wrap gap-1">
                  {item.stages.map((stage) => (
                    <Tag key={stage} color="gray">
                      {labels.stage(stage)}
                    </Tag>
                  ))}
                </span>
              ) : (
                <span className="text-fg-subtle">Any stage</span>
              )}
            </KeyValue>
            {item.tags.length ? (
              <KeyValue label="Tags">
                <span className="flex flex-wrap gap-1">
                  {item.tags.map((tag) => (
                    <Tag key={tag} color="blue">
                      {tag}
                    </Tag>
                  ))}
                </span>
              </KeyValue>
            ) : null}
            <KeyValue label="Added">
              {item.created_by ? `${item.created_by.name}, ` : ""}
              {formatDate(item.created_at)}
            </KeyValue>
            <KeyValue label="Used">{item.uses ? `${item.uses} ${item.uses === 1 ? "time" : "times"}, last ${formatRelative(item.last_used_at, now)}` : "Not yet"}</KeyValue>
            <KeyValue label="Link">
              <a href={item.url} target="_blank" rel="noreferrer noopener" className="text-xs break-all text-fg-muted underline underline-offset-2 hover:text-fg">
                {item.url}
              </a>
            </KeyValue>
          </dl>
          {on.pin ? (
            <Button variant="ghost" size="sm" className="self-start" onClick={() => on.pin?.(item)}>
              {item.pinned ? <PinOff /> : <Pin />} {item.pinned ? "Unpin" : "Pin to the top"}
            </Button>
          ) : null}
        </aside>
      </div>
    </Dialog>
  );
}
