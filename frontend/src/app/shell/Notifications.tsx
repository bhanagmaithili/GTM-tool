import { Bell } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { InboxItemRow } from "@/features/inbox/InboxItemRow";
import { useInboxActions } from "@/features/inbox/useInboxActions";
import { useGetInbox, useGetInboxCounts } from "@/shared/api/generated/inbox/inbox";
import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { asWorkspace, useWorkingIn } from "@/shared/session/workspace";
import { useNow } from "@/shared/lib/useNow";
import { isMarketingRole } from "./marketingFence";
import { Button, EmptyState, Popover, PopoverContent, PopoverTrigger, Skeleton, Tooltip } from "@/shared/ui";

export const SALES_EMPTY = "Reminders and alerts about your prospects and deals show up here.";
export const MARKETING_EMPTY = "Nothing needs you right now. Pieces to approve, themes to choose and drafts to read will show here.";

/**
 * The inbox at a glance: what needs you first, then unread news, each one a click from done or snoozed.
 * The count polls every 45s while the tab is visible; the full inbox is a page of its own.
 */
export function Notifications({ className }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const now = useNow();
  const { data: me } = useMe();
  const workingIn = useWorkingIn(asWorkspace(me?.home_workspace));
  const marketing = isMarketingRole(me?.role) || workingIn === "marketing"; // Marketing people (and anyone working in Marketing) read Marketing's words; Sales and Partners keep theirs
  const counts = useGetInboxCounts({ query: { refetchInterval: 45_000, refetchOnWindowFocus: true, staleTime: 20_000 } });
  const action = useGetInbox({ box: "action" }, { query: { enabled: open, staleTime: 0 } });
  const updates = useGetInbox({ box: "updates" }, { query: { enabled: open, staleTime: 0 } });
  const actions = useInboxActions(() => setOpen(false));
  const c = counts.data;
  const unread = (c?.action ?? 0) + (c?.updates ?? 0);
  const todo = (action.data?.items ?? []).slice(0, 6);
  const news = (updates.data?.items ?? []).filter((item) => !item.read).slice(0, 4);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip content="Inbox" side="bottom">
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={unread ? `${unread} in your inbox` : "Inbox"} className={cn("relative", className)}>
            <Bell />
            {/* A new count pulses twice (keyed on it), then rests: the beacon for an unread alert. */}
            {unread ? (
              <span
                key={unread}
                aria-hidden
                // Centred at any count: no inherited line height, figures of one width, a circle for one digit and a pill past it.
                className="absolute top-0 right-0 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] leading-none font-semibold tabular-nums text-ink-fg motion-beacon [--ui-beacon-color:var(--ui-danger)] [--ui-beacon-count:2] [--ui-beacon-scale:2]"
              >
                {unread > 99 ? "99+" : unread}
              </span>
            ) : null}
          </Button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="start" side="right" className="flex max-h-[min(34rem,80vh)] w-[min(26rem,calc(100vw-1.5rem))] flex-col">
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-3.5">
          <span className="text-sm font-semibold">Inbox</span>
          <Button variant="ghost" size="xs" asChild>
            <Link to="/inbox" onClick={() => setOpen(false)}>
              Open inbox
            </Link>
          </Button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-3.5">
          {action.isLoading || updates.isLoading ? (
            <div className="flex flex-col gap-2 py-3">
              <Skeleton className="h-10" />
              <Skeleton className="h-10" />
            </div>
          ) : !todo.length && !news.length ? (
            <EmptyState icon={Bell} title="You're all caught up" description={marketing ? MARKETING_EMPTY : SALES_EMPTY} />
          ) : (
            <>
              {todo.length ? (
                <section aria-label="Needs action">
                  <h3 className="pt-3 text-xs font-medium text-fg-muted">Needs action{c?.action && c.action > todo.length ? ` · ${c.action}` : ""}</h3>
                  <ul className="flex flex-col divide-y divide-line-subtle">
                    {todo.map((item) => (
                      <InboxItemRow key={item.id} item={item} actions={actions} now={now} compact />
                    ))}
                  </ul>
                </section>
              ) : null}
              {news.length ? (
                <section aria-label="Updates">
                  <h3 className="pt-3 text-xs font-medium text-fg-muted">Updates</h3>
                  <ul className="flex flex-col divide-y divide-line-subtle">
                    {news.map((item) => (
                      <InboxItemRow key={item.id} item={item} actions={actions} now={now} compact />
                    ))}
                  </ul>
                </section>
              ) : null}
            </>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
