import { History as HistoryIcon, Plus, X } from "lucide-react";

import { useGetZippyStatus, useGetZippyThread } from "@/shared/api/generated/assistant/assistant";
import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { Button, Skeleton, Tooltip } from "@/shared/ui";
import { useZippy } from "./context";
import { Composer } from "./Composer";
import { Conversation } from "./Conversation";
import { History } from "./History";
import { Welcome } from "./Welcome";
import { ZippyMark } from "./ZippyMark";

const money = (value: number) => (value > 0 && value < 0.01 ? "under $0.01" : `$${value < 10 ? value.toFixed(2) : value.toFixed(0)}`);

/** Zippy beside the work: docked on wide screens so the record stays in view, full screen on a phone. */
export function ZippyPanel({ className }: { className?: string }) {
  const zippy = useZippy();
  const me = useMe().data;
  const status = useGetZippyStatus({ page: zippy.page?.type ?? "home" }, { query: { staleTime: 30_000 } });
  const thread = useGetZippyThread(zippy.threadId ?? "", { query: { enabled: Boolean(zippy.threadId) } });
  const messages = zippy.threadId ? (thread.data?.messages ?? []) : [];
  const s = status.data;
  const empty = !messages.length && !zippy.live;

  return (
    <aside data-ui="" aria-label="Zippy" className={cn("flex h-full min-h-0 flex-col bg-surface font-ui", className)}>
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-3">
        <ZippyMark className="size-6" live={s?.available} />
        <div className="min-w-0 flex-1 leading-tight">
          <p className="text-sm font-semibold tracking-tight text-fg">Zippy</p>
          <p className="truncate text-[11px] text-fg-muted">{thread.data && zippy.view === "chat" && !empty ? thread.data.title : "Beacon's sales assistant"}</p>
        </div>
        <Tooltip content="New conversation">
          <Button size="icon" variant="ghost" aria-label="New conversation" onClick={() => zippy.openThread(null)}>
            <Plus />
          </Button>
        </Tooltip>
        <Tooltip content="Conversations">
          <Button
            size="icon"
            variant="ghost"
            aria-label="Conversations"
            aria-pressed={zippy.view === "history"}
            onClick={() => zippy.setView(zippy.view === "history" ? "chat" : "history")}
          >
            <HistoryIcon />
          </Button>
        </Tooltip>
        <Tooltip content="Close (⌘J)">
          <Button size="icon" variant="ghost" aria-label="Close Zippy" onClick={() => zippy.setOpen(false)}>
            <X />
          </Button>
        </Tooltip>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {zippy.view === "history" ? (
          <History current={zippy.threadId} onOpen={zippy.openThread} />
        ) : zippy.threadId && thread.isLoading && !zippy.live ? (
          <Skeleton className="m-4 h-40" />
        ) : empty ? (
          <Welcome name={me?.name ?? ""} page={zippy.page} status={s} onStart={(key, label, shown) => zippy.ask({ playbook: key, label, shown })} />
        ) : (
          <Conversation threadId={zippy.threadId} messages={messages} live={zippy.live} />
        )}
      </div>

      {zippy.view === "chat" ? (
        <>
          <Composer
            busy={zippy.busy}
            disabled={!s?.available}
            page={zippy.page}
            onSend={(text, withPage) => zippy.ask({ text, page: withPage ? zippy.page : null })}
            onStop={zippy.stop}
          />
          {s ? (
            <p className="-mt-1.5 px-4 pb-2 text-[11px] text-fg-subtle">
              {s.limit_usd !== null ? `${money(s.spent_usd)} of ${money(s.limit_usd)} used this month` : `${money(s.spent_usd)} used this month`}
              {" · Answers come from the CRM; check before you send."}
            </p>
          ) : null}
        </>
      ) : null}
    </aside>
  );
}

/** Where the panel lives in the app frame: a column on wide screens, over the page below that. */
export function ZippyDock() {
  const zippy = useZippy();
  if (!zippy.open) return null;
  return (
    <ZippyPanel className="fixed inset-0 z-[250] sm:inset-y-0 sm:right-0 sm:left-auto sm:w-[26rem] sm:border-l sm:border-line sm:shadow-pop xl:static xl:z-auto xl:shadow-none" />
  );
}

/** For the classic frame: Zippy over the page at every width, opened from the corner button. */
export function ZippyOverlay() {
  const zippy = useZippy();
  if (!zippy.open) {
    return (
      <button
        type="button"
        data-ui=""
        aria-label="Ask Zippy (⌘J)"
        onClick={() => zippy.setOpen(true)}
        className="fixed right-4 bottom-20 z-[240] grid size-11 place-items-center rounded-2xl bg-brand-tile shadow-pop transition-transform hover:scale-105 md:bottom-5"
      >
        <ZippyMark className="size-7" live />
      </button>
    );
  }
  return <ZippyPanel className="fixed inset-0 z-[250] sm:inset-y-0 sm:right-0 sm:left-auto sm:w-[26rem] sm:border-l sm:border-line sm:shadow-pop" />;
}
