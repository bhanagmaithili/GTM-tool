import { useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Pin, PinOff, Trash2 } from "lucide-react";
import { useState } from "react";

import { getListZippyThreadsQueryKey, useDeleteZippyThread, useListZippyThreads, useUpdateZippyThread } from "@/shared/api/generated/assistant/assistant";
import { formatRelative } from "@/shared/lib/format";
import { EmptyState, SearchInput, Skeleton, Tooltip } from "@/shared/ui";

/** Your conversations: pinned first, then the latest. Rename with a double click. */
export function History({ current, onOpen }: { current: string | null; onOpen: (id: string | null) => void }) {
  const queryClient = useQueryClient();
  const threads = useListZippyThreads();
  const update = useUpdateZippyThread();
  const remove = useDeleteZippyThread();
  const [query, setQuery] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListZippyThreadsQueryKey() });
  const shown = (threads.data ?? []).filter((t) => t.title.toLowerCase().includes(query.trim().toLowerCase()));

  if (threads.isLoading) return <Skeleton className="m-4 h-40" />;
  return (
    <div className="flex flex-col gap-2 p-3">
      <SearchInput value={query} onChange={setQuery} placeholder="Find a conversation" aria-label="Find a conversation" />
      {!shown.length ? (
        <EmptyState title={query ? "No conversation matches" : "No conversations yet"} />
      ) : (
        <ul className="flex flex-col">
          {shown.map((thread) => (
            <li
              key={thread.id}
              className="group flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-surface-overlay aria-[current=true]:bg-brand-soft"
              aria-current={thread.id === current}
            >
              <MessageSquare aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
              {renaming === thread.id ? (
                <input
                  autoFocus
                  aria-label="Conversation name"
                  defaultValue={thread.title}
                  className="min-w-0 flex-1 rounded border border-line bg-surface px-1 text-sm"
                  onBlur={(event) => {
                    setRenaming(null);
                    const title = event.target.value.trim();
                    if (title && title !== thread.title) void update.mutateAsync({ threadId: thread.id, data: { title } }).then(refresh);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") event.currentTarget.blur();
                    if (event.key === "Escape") setRenaming(null);
                  }}
                />
              ) : (
                <button type="button" onClick={() => onOpen(thread.id)} onDoubleClick={() => setRenaming(thread.id)} className="min-w-0 flex-1 text-left">
                  <span className="block truncate text-sm text-fg">{thread.title}</span>
                  <span className="block text-[11px] text-fg-subtle">{formatRelative(thread.updated_at)}</span>
                </button>
              )}
              <Tooltip content={thread.pinned ? "Unpin" : "Pin"}>
                <button
                  type="button"
                  aria-label={thread.pinned ? "Unpin" : "Pin"}
                  onClick={() => void update.mutateAsync({ threadId: thread.id, data: { pinned: !thread.pinned } }).then(refresh)}
                  className={thread.pinned ? "text-brand-strong" : "text-fg-subtle opacity-0 group-hover:opacity-100 focus:opacity-100"}
                >
                  {thread.pinned ? <PinOff className="size-3.5" /> : <Pin className="size-3.5" />}
                </button>
              </Tooltip>
              <Tooltip content="Delete">
                <button
                  type="button"
                  aria-label="Delete conversation"
                  className="text-fg-subtle opacity-0 group-hover:opacity-100 hover:text-danger focus:opacity-100"
                  onClick={() => {
                    if (!window.confirm(`Delete “${thread.title}”?`)) return;
                    void remove.mutateAsync({ threadId: thread.id }).then(() => {
                      if (thread.id === current) onOpen(null);
                      return refresh();
                    });
                  }}
                >
                  <Trash2 className="size-3.5" />
                </button>
              </Tooltip>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
