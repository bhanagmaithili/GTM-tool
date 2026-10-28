import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { createZippyThread, getGetZippyStatusQueryKey, getGetZippyThreadQueryKey, getListZippyThreadsQueryKey } from "@/shared/api/generated/assistant/assistant";
import { apiStream, isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { ZippyContext, type ZippyState } from "./context";
import { usePageContext } from "./pageContext";
import type { Ask, LiveTurn, ZippyEvent } from "./types";

const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** Zippy's state for the whole app: open or closed, the conversation, and the answer being written. ⌘J toggles it. */
export function ZippyProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const page = usePageContext();
  // Zippy reads deals and the team's numbers, so it isn't for the agency (the API refuses it too).
  const allowed = useMe().data?.in_team !== false;
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"chat" | "history">("chat");
  const [threadId, setThreadId] = useState<string | null>(null);
  const [live, setLive] = useState<LiveTurn | null>(null);
  const abort = useRef<AbortController | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (allowed && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "j") {
        event.preventDefault();
        setOpen((current) => !current);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [allowed]);

  const onEvent = useCallback((event: ZippyEvent) => {
    setLive((turn) => {
      if (!turn) return turn;
      if (event.type === "thinking") return { ...turn, doing: event.label };
      if (event.type === "step") return { ...turn, doing: null, steps: [...turn.steps, { label: event.label, error: event.error }] };
      if (event.type === "text") return { ...turn, doing: null, text: turn.text + event.delta };
      if (event.type === "card") return { ...turn, cards: [...turn.cards, event.card] };
      return turn;
    });
  }, []);

  const ask = useCallback(
    async ({ text, playbook, label, shown, page: given, fresh }: Ask) => {
      if (busy.current) return;
      busy.current = true;
      const context = given === undefined ? page : given;
      setOpen(true);
      setView("chat");
      setLive({ question: shown || text?.trim() || label || "", playbook: playbook ? (label ?? null) : null, text: "", steps: [], doing: "Reading", cards: [], error: null });
      let id = fresh ? null : threadId;
      let stored = false;
      try {
        if (!id) {
          id = (await createZippyThread({ context: context ?? null })).id;
          setThreadId(id);
        }
        abort.current = new AbortController();
        await apiStream(
          `/api/v2/assistant/threads/${id}/messages?tz=${encodeURIComponent(zone())}`,
          { text: text?.trim() || null, playbook: playbook ?? null, context: context ?? null },
          (raw) => {
            stored = true;
            onEvent(raw as ZippyEvent);
          },
          abort.current.signal,
        );
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          const message = isApiError(error) ? error.message : "Couldn't reach Zippy. Check the connection and try again.";
          setLive((turn) => (turn ? { ...turn, doing: null, error: message } : turn));
        }
      } finally {
        abort.current = null;
        busy.current = false;
        if (id) await queryClient.invalidateQueries({ queryKey: getGetZippyThreadQueryKey(id) });
        await queryClient.invalidateQueries({ queryKey: getListZippyThreadsQueryKey() });
        await queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]) === getGetZippyStatusQueryKey()[0] });
        // A turn the server stored now shows from the conversation; a refused one stays visible with its reason.
        setLive((turn) => (stored || !turn?.error ? null : turn));
      }
    },
    [onEvent, page, queryClient, threadId],
  );

  const value = useMemo<ZippyState>(
    () => ({
      open: open && allowed,
      setOpen: (next) => allowed && setOpen(next),
      view,
      setView,
      threadId,
      openThread: (id) => {
        setThreadId(id);
        setLive(null);
        setView("chat");
      },
      live,
      busy: live !== null && !live.error,
      ask: (request) => void (allowed && ask(request)),
      stop: () => abort.current?.abort(),
      page,
    }),
    [allowed, ask, live, open, page, threadId, view],
  );
  return <ZippyContext.Provider value={value}>{children}</ZippyContext.Provider>;
}
