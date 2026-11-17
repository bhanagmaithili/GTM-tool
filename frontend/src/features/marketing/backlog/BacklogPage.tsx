import { Lightbulb, Plus, Sparkles } from "lucide-react";
import { useState } from "react";

import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast, Tooltip } from "@/shared/ui";
import { acceptedLine, FILTERS, STATUS } from "./backlog";
import { useMe } from "@/shared/session/me";
import { AcceptStepCard } from "./AcceptStepCard";
import { type BacklogStatus, useAcceptStep, useAskForSuggestions, useBacklogChannels, useBacklogItems, useSuggestStatus } from "./backlogApi";
import { ItemDialog } from "./ItemDialog";
import { NewItemDialog } from "./NewItemDialog";
import { ThemeAsk } from "./ThemeAsk";

/** Ideas for each channel (a content topic, an ad angle, an event, an outreach play). The channel's owner accepts, edits, rejects or adds; the next accepted idea becomes the theme of the channel's next run. Nothing is sent from here. */
export function BacklogPage() {
  const channels = useBacklogChannels();
  const [picked, setPicked] = useState<string | null>(null);
  const [status, setStatus] = useState<BacklogStatus>("suggested");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const channel = channels.data?.find((c) => c.id === picked) ?? channels.data?.[0];
  const items = useBacklogItems(channel?.id ?? null, status);
  const suggest = useSuggestStatus();
  const { data: me } = useMe();
  const acceptStep = useAcceptStep();
  const ask = useAskForSuggestions();
  const canAsk = Boolean(channel?.can_manage && suggest.data?.ready);
  const askNow = async (theme?: string) => {
    if (!channel) return;
    try {
      toast.success((await ask.mutateAsync(theme ? { channelId: channel.id, theme } : channel.id)).message);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The agent wasn't asked");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Lightbulb />
          </IconMark>
        }
        title="Backlog"
        description="Ideas for each channel. The channel's owner accepts, edits or rejects them, and the next accepted one becomes the theme of its next run."
        actions={
          channel ? (
            <>
              <Tooltip content={suggest.data?.ready ? (channel.can_manage ? "Ask the Marketing agent for ideas for this channel." : "Only this channel's owner asks for ideas.") : (suggest.data?.message ?? "Suggestions from the Marketing agent aren't switched on yet.")}>
                <span>
                  <Button size="sm" disabled={!canAsk} loading={ask.isPending} onClick={() => void askNow()}>
                    <Sparkles /> Suggest more
                  </Button>
                </span>
              </Tooltip>
              <Button size="sm" variant="primary" disabled={!channel.can_manage} onClick={() => setAdding(true)}>
                <Plus /> Add an idea
              </Button>
            </>
          ) : null
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {channels.isLoading ? (
          <Skeleton className="h-48" />
        ) : channels.error || !channels.data ? (
          <ErrorState title="Couldn't load the channels" />
        ) : channels.data.length === 0 ? (
          <EmptyState title="No channels yet" description="The Marketing plan has no channels, so there is nothing to keep a backlog for." />
        ) : (
          <>
            <div className="flex flex-wrap gap-2" role="tablist" aria-label="Channel">
              {channels.data.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  role="tab"
                  aria-selected={c.id === channel?.id}
                  onClick={() => setPicked(c.id)}
                  className={`rounded-md border px-3 py-1.5 text-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none ${c.id === channel?.id ? "border-accent bg-surface-raised font-medium" : "border-line-subtle bg-surface hover:bg-surface-raised"}`}
                >
                  {c.name}
                  <span className="ml-2 text-fg-muted">{c.counters.accepted} ready</span>
                </button>
              ))}
            </div>
            {channel ? (
              <p className="text-sm text-fg-muted">
                {channel.motion_name} · {channel.owner ? `Owner: ${channel.owner.name}` : (channel.owner_note ?? "No owner named yet")} · {acceptedLine(channel.counters)}
                {channel.can_manage ? "" : " · You can read this backlog; its owner decides."}
              </p>
            ) : null}
            {/pillar/i.test(channel?.name ?? "") ? (
              <ThemeAsk disabled={!canAsk} busy={ask.isPending} why={suggest.data?.ready ? (channel?.can_manage ? "Ask the Marketing agent for ideas on your theme." : "Only this channel's owner asks for ideas.") : (suggest.data?.message ?? "Suggestions from the Marketing agent aren't switched on yet.")} onAsk={askNow} />
            ) : null}
            {me?.is_admin && acceptStep.data ? <AcceptStepCard key={String(acceptStep.data.on) + (acceptStep.data.role ?? acceptStep.data.approver?.id ?? "")} step={acceptStep.data} /> : null}
            <div className="max-w-full min-w-0 self-start overflow-x-auto">
              <Segmented label="Show" options={FILTERS.map((f) => ({ ...f, label: `${f.label} (${channel?.counters[f.value] ?? 0})` }))} value={status} onChange={setStatus} />
            </div>
            {items.isLoading ? (
              <Skeleton className="h-40" />
            ) : items.error || !items.data ? (
              <ErrorState title="Couldn't load the ideas" />
            ) : items.data.length === 0 ? (
              <EmptyState title={`Nothing ${STATUS[status].label.toLowerCase()}`} description={status === "accepted" ? "Accept a suggestion or add an idea: the next accepted idea is the theme of the next run." : "Nothing here at the moment."} />
            ) : (
              <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line-subtle bg-surface">
                {items.data.map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => setOpen(item.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="min-w-0 break-words font-medium">{item.title}</span>
                        <Tag color={STATUS[item.status].color}>{STATUS[item.status].label}</Tag>
                        {item.awaiting_approval ? <Tag color="amber">Waiting for approval</Tag> : null}
                      </span>
                      {item.why_now ? <span className="text-sm">{item.why_now}</span> : null}
                      <span className="text-sm text-fg-muted">
                        {item.source_label}
                        {item.target_phrase ? ` · ${item.target_phrase}` : ""}
                        {item.audience ? ` · for ${item.audience}` : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
      {adding && channel ? (
        <NewItemDialog
          channelId={channel.id}
          channelName={channel.name}
          onClose={() => setAdding(false)}
          onMade={(id) => {
            setAdding(false);
            setStatus("accepted");
            setOpen(id);
          }}
        />
      ) : null}
      {open ? <ItemDialog id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default BacklogPage;
