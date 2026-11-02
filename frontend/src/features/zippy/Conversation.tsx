import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { getGetZippyThreadQueryKey } from "@/shared/api/generated/assistant/assistant";
import type { MessageView } from "@/shared/api/generated/model";
import { UserBubble, ZippyBubble } from "./Bubble";
import type { LiveTurn } from "./types";

interface Props {
  threadId: string | null;
  messages: MessageView[];
  live: LiveTurn | null;
}

/** The conversation, newest at the bottom, following the answer as it streams in. */
export function Conversation({ threadId, messages, live }: Props) {
  const queryClient = useQueryClient();
  const end = useRef<HTMLDivElement>(null);
  const refresh = () => (threadId ? void queryClient.invalidateQueries({ queryKey: getGetZippyThreadQueryKey(threadId) }) : undefined);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, live?.text, live?.steps.length, live?.cards.length, live?.error]);

  return (
    <div className="flex flex-col gap-5 px-4 py-4">
      {messages.map((message) =>
        message.role === "user" ? (
          <UserBubble key={message.id} text={message.text} />
        ) : (
          <ZippyBubble
            key={message.id}
            text={message.text}
            steps={(message.steps ?? []).map((label) => ({ label, error: (message.failed_steps ?? []).includes(label) }))}
            cards={message.cards ?? []}
            records={message.records}
            cost={message.cost_usd ?? 0}
            onDecided={refresh}
          />
        ),
      )}
      {live ? (
        <>
          <UserBubble text={live.question} playbook={live.playbook} />
          {live.error ? (
            <p className="rounded-md border border-line bg-surface-raised px-3 py-2 text-sm text-fg-muted">{live.error}</p>
          ) : (
            // Its cards are saved with the answer, so they can't be applied until it's stored.
            <ZippyBubble text={live.text} steps={live.steps} cards={live.cards} doing={live.doing ?? (live.text ? null : "Thinking")} writing />
          )}
        </>
      ) : null}
      <div ref={end} />
    </div>
  );
}
