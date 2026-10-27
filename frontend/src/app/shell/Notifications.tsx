import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BriefcaseBusiness, X } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { notifications, type AppNotification } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, Popover, PopoverContent, PopoverTrigger, Skeleton, toast, Tooltip } from "@/shared/ui";
import { preferRebuilt } from "./nav";

const COUNT_KEY = ["shell", "notifications", "unread"];
const LIST_KEY = ["shell", "notifications", "list"];
const SUGGEST_DEAL = "meeting_booked_suggest_deal";

// Where a notification leads: its prospect, its deal, or a link it carries.
function targetOf(notification: AppNotification): string | null {
  const payload = (notification.action_payload ?? {}) as { contact_id?: unknown; deal_id?: unknown; url?: unknown };
  if (notification.type === SUGGEST_DEAL) return null; // its button owns navigation
  if (typeof payload.contact_id === "string" && payload.contact_id) return `/contacts/${payload.contact_id}`;
  if (typeof payload.deal_id === "string" && payload.deal_id) return `/pipeline?deal=${payload.deal_id}`;
  if (typeof payload.url === "string" && payload.url) return payload.url;
  return null;
}

/**
 * Signals the system noticed for you, which fade once acknowledged (tasks are
 * the durable to-dos). The count polls every 45s while the tab is visible.
 */
export function Notifications({ className }: { className?: string }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [open, setOpen] = useState(false);
  const count = useQuery({
    queryKey: COUNT_KEY,
    queryFn: notifications.unreadCount,
    refetchInterval: 45_000,
    refetchOnWindowFocus: true,
    staleTime: 20_000,
  });
  const list = useQuery({ queryKey: LIST_KEY, queryFn: notifications.list, enabled: open, staleTime: 0 });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: COUNT_KEY });
    void queryClient.invalidateQueries({ queryKey: LIST_KEY });
  };
  const onError = (error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't update notifications");
  const markRead = useMutation({ mutationFn: notifications.markRead, onSettled: refresh });
  const dismiss = useMutation({ mutationFn: notifications.dismiss, onSettled: refresh, onError });
  const dismissAll = useMutation({ mutationFn: notifications.dismissAll, onSettled: refresh, onError });
  const accept = useMutation({
    mutationFn: notifications.accept,
    onSuccess: (result, id) => {
      const accepted = list.data?.find((n) => n.id === id);
      if (accepted?.type === SUGGEST_DEAL && result.deal_id) {
        setOpen(false);
        navigate(preferRebuilt(`/pipeline?deal=${result.deal_id}`, me?.flags ?? []));
      }
    },
    onSettled: refresh,
    onError,
  });

  const unread = count.data?.unread ?? 0;
  const visible = (list.data ?? []).filter((n) => !n.dismissed_at);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip content="Notifications" side="bottom">
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={unread ? `${unread} new notifications` : "Notifications"} className={cn("relative", className)}>
            <Bell />
            {unread ? (
              <span aria-hidden className="absolute top-0.5 right-0.5 grid h-3.5 min-w-3.5 place-items-center rounded-full bg-danger px-0.5 text-[9px] font-semibold text-ink-fg">
                {unread > 99 ? "99+" : unread}
              </span>
            ) : null}
          </Button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="start" side="right" className="flex max-h-[min(32rem,80vh)] w-[min(24rem,calc(100vw-1.5rem))] flex-col">
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-3.5">
          <span className="text-sm font-semibold">Notifications</span>
          {visible.length ? (
            <Button variant="ghost" size="xs" loading={dismissAll.isPending} onClick={() => dismissAll.mutate()}>
              Clear all
            </Button>
          ) : null}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {list.isLoading ? (
            <div className="flex flex-col gap-2 p-3.5">
              <Skeleton className="h-10" />
              <Skeleton className="h-10" />
            </div>
          ) : visible.length === 0 ? (
            <EmptyState icon={Bell} title="You're all caught up" description="Signals about your prospects and deals show up here." />
          ) : (
            <ul className="divide-y divide-line-subtle">
              {visible.map((n) => {
                const target = targetOf(n);
                const reviewMode = (n.action_payload as { mode?: string } | undefined)?.mode === "review";
                return (
                  <li key={n.id} className="group/item relative">
                    <div
                      role={target ? "button" : undefined}
                      tabIndex={target ? 0 : undefined}
                      onClick={() => {
                        if (!target) return;
                        if (!n.read_at) markRead.mutate(n.id);
                        setOpen(false);
                        navigate(preferRebuilt(target, me?.flags ?? []));
                      }}
                      onKeyDown={(event) => {
                        if (target && (event.key === "Enter" || event.key === " ")) {
                          event.preventDefault();
                          event.currentTarget.click();
                        }
                      }}
                      className={cn("flex gap-2.5 px-3.5 py-3 pr-9", target && "cursor-pointer hover:bg-surface-raised")}
                    >
                      <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read_at ? "bg-transparent" : "bg-accent")} />
                      <div className="min-w-0 flex-1">
                        <p className={cn("text-sm", n.read_at ? "text-fg-muted" : "font-medium text-fg")}>{n.title}</p>
                        {n.body ? <p className="mt-0.5 line-clamp-2 text-xs text-fg-muted">{n.body}</p> : null}
                        <p className="mt-1 text-2xs text-fg-subtle">
                          {formatRelative(n.created_at)}
                          {n.accepted_at ? " · accepted" : ""}
                        </p>
                        {n.type === SUGGEST_DEAL && !n.accepted_at ? (
                          <Button size="xs" variant="primary" className="mt-2" loading={accept.isPending && accept.variables === n.id} onClick={() => accept.mutate(n.id)}>
                            <BriefcaseBusiness /> {reviewMode ? "Open deal" : "Create deal"}
                          </Button>
                        ) : null}
                      </div>
                    </div>
                    <button
                      type="button"
                      aria-label="Dismiss"
                      onClick={() => dismiss.mutate(n.id)}
                      className="absolute top-2.5 right-2.5 grid size-6 place-items-center rounded-md text-fg-subtle opacity-0 group-hover/item:opacity-100 hover:bg-surface-overlay hover:text-fg focus-visible:opacity-100"
                    >
                      <X className="size-3.5" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
