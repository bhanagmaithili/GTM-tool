import { useState } from "react";

import { useAskForSuggestions, useBacklogChannels, useBacklogItems, useSuggestStatus } from "@/features/marketing/backlog/backlogApi";
import { ApiError } from "@/shared/api/http";
import { Button, toast } from "@/shared/ui";
import type { BriefSlot } from "./planApi";

const MAX_IDEAS = 6;
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be started. Try again.");

/** Get ideas inside a slot's brief: the channel's ideas from the Backlog (Up next first, then To review), one click fills the topic, and "Get ideas" asks the Marketing agent for more (the same idea slot as the Backlog page, no new paid tool).
 * Nothing is accepted or sent from here: it only fills the topic the person then saves. */
export function GetIdeasBlock({ item, onTopic }: { item: BriefSlot; onTopic: (topic: string) => void }) {
  const channels = useBacklogChannels();
  const channel = (channels.data ?? []).find((c) => c.name === item.channel);
  const status = useSuggestStatus();
  const accepted = useBacklogItems(channel?.id ?? null, "accepted");
  const suggested = useBacklogItems(channel?.id ?? null, "suggested");
  const ask = useAskForSuggestions();
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered" || !channel) return null;
  const ideas = [...(accepted.data ?? []), ...(suggested.data ?? [])].slice(0, MAX_IDEAS);
  const notReady = status.data?.ready === false;
  const blocked = notReady || channel.running === true || !channel.can_manage;
  const hint = notReady
    ? status.data?.message ?? "Suggestions from the Marketing agent aren't switched on yet."
    : channel.running
      ? "The Marketing agent is already working on ideas for this channel. They arrive here when it finishes."
      : !channel.can_manage
        ? "Only this channel's owner, a marketing head or an admin can ask for new ideas."
        : "Ideas arrive in a few minutes. Reopen this brief to see them.";
  const go = () => ask.mutate(channel.id, { onSuccess: (r) => { setError(null); toast.success(r.message || "Asked the Marketing agent for ideas."); }, onError: (e) => setError(why(e)) });
  return (
    <section aria-label="Get ideas" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Ideas for {channel.name}</h3>
        <Button size="sm" variant="secondary" className="ml-auto" disabled={blocked} loading={ask.isPending} onClick={go}>
          Get ideas
        </Button>
      </div>
      {ideas.length ? (
        <div className="flex flex-col gap-1" aria-label="Ideas for the topic">
          <p className="text-xs text-fg-muted">Pick one to use it as the topic.</p>
          <div className="flex flex-wrap gap-1.5">
            {ideas.map((idea) => (
              <button key={idea.id} type="button" className="max-w-full rounded-full border border-line px-2.5 py-1 text-left text-xs text-fg hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => onTopic(idea.title)}>
                {idea.title}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <p className="text-xs text-fg-muted">{hint}</p>
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
