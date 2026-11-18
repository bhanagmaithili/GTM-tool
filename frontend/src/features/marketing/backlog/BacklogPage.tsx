import { Lightbulb, Settings } from "lucide-react";
import { useMemo, useState } from "react";

import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton } from "@/shared/ui";
import { useMe } from "@/shared/session/me";
import { type BacklogChannel, useAskForSuggestions, useBacklogChannels, useSuggestStatus } from "./backlogApi";
import { ChannelHeader } from "./ChannelHeader";
import { ChannelSettingsDrawer } from "./ChannelSettingsDrawer";
import { ChannelRail, type RailView } from "./ChannelRail";
import { GetIdeasBox } from "./GetIdeasBox";
import { TAB_OF_LINK } from "./backlog";
import { IdeaTabs } from "./IdeaTabs";
import { ItemDialog } from "./ItemDialog";
import { NewItemDialog } from "./NewItemDialog";

const OFF = "Suggestions from the Marketing agent aren't switched on yet.";

/** Ideas for each channel (a content topic, an ad angle, an event, an outreach play). A rail of channels on the left, the picked channel's header, one Get ideas box and its ideas on the right. The channel's owner accepts, edits, rejects or adds; the next accepted idea becomes the theme of the channel's next run. Nothing is sent from here. */
export function BacklogPage() {
  const channels = useBacklogChannels();
  const { data: me } = useMe();
  const suggest = useSuggestStatus();
  const ask = useAskForSuggestions();
  const wanted = new URLSearchParams(window.location.search).get("channel")?.toLowerCase(); // a link such as /marketing/backlog?channel=Pillar%20pages opens on that channel (its id or its name)
  const wantedTab = TAB_OF_LINK[new URLSearchParams(window.location.search).get("tab") ?? ""]; // ?tab=to_review | up_next | used: where a My day item lands
  const [picked, setPicked] = useState<string | null>(null);
  const [chosenView, setChosenView] = useState<RailView | null>(null);
  const [query, setQuery] = useState("");
  const [showParked, setShowParked] = useState(false);
  const [adding, setAdding] = useState(false);
  const [made, setMade] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [askError, setAskError] = useState<string | null>(null);
  const [settings, setSettings] = useState(false);

  const all = channels.data ?? [];
  const mine = (c: BacklogChannel) => c.is_mine ?? Boolean(me && c.owner?.id === me.id);
  const isHead = me?.is_admin || me?.role === "marketing_head";
  const deepLinked = all.find((c) => c.id.toLowerCase() === wanted || c.name.toLowerCase() === wanted);
  const view: RailView = chosenView ?? (isHead || !all.some(mine) || (deepLinked && !mine(deepLinked)) ? "all" : "mine");
  const shown = useMemo(() => all.filter((c) => (showParked || !c.parked || c.id === picked || c === deepLinked) && (view === "all" || mine(c)) && c.name.toLowerCase().includes(query.trim().toLowerCase())), [all, showParked, view, query, picked, me]); // eslint-disable-line react-hooks/exhaustive-deps
  const channel = shown.find((c) => c.id === picked) ?? shown.find((c) => c === deepLinked) ?? shown[0];

  // Falling back to another channel is never silent: a link or a pick that matches nothing says which channel is shown instead.
  const missing = (picked && !shown.some((c) => c.id === picked)) || (wanted && !picked && !deepLinked);
  const fallbackNotice = missing && channel ? `Channel not found: showing ${channel.name}` : null;

  const canAsk = Boolean(channel?.can_manage && suggest.data?.ready);
  // The button is never silently grey: the line under it always says why.
  const hint = !channel?.can_manage
    ? "You can read this backlog; its owner decides."
    : suggest.error
      ? `Couldn't check whether the Marketing agent is ready: ${suggest.error instanceof Error ? suggest.error.message : "request failed"}`
      : !suggest.data
        ? "Checking…"
        : suggest.data.ready
          ? "Ask the Marketing agent for ideas."
          : (suggest.data.message ?? OFF);
  const askNow = async (theme?: string) => {
    if (!channel) return;
    setNotice(null);
    setAskError(null);
    try {
      setNotice((await ask.mutateAsync(theme ? { channelId: channel.id, theme } : channel.id)).message);
    } catch (error) {
      const message = error instanceof Error ? error.message : "The agent wasn't asked";
      if (/already/i.test(message)) setNotice(message);
      else setAskError(message);
    }
  };

  return (
    <Page>
      <PageHeader icon={<IconMark><Lightbulb /></IconMark>} title="Backlog" description="Ideas for each channel. The channel's owner accepts, edits or rejects them, and the next accepted one becomes the theme of its next run." />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {channels.isLoading ? (
          <Skeleton className="h-48" />
        ) : channels.error || !channels.data ? (
          <ErrorState title="Couldn't load the channels" />
        ) : channels.data.length === 0 ? (
          <EmptyState title="No channels yet" description="The Marketing plan has no channels, so there is nothing to keep a backlog for." />
        ) : (
          <div className="flex flex-col gap-5 md:flex-row md:items-start">
            <ChannelRail channels={shown} selectedId={channel?.id} view={view} onView={setChosenView} query={query} onQuery={setQuery} showParked={showParked} onShowParked={setShowParked} hasParked={all.some((c) => c.parked)} onPick={(id) => { setPicked(id); setNotice(null); setAskError(null); }} />
            <div className="flex min-w-0 flex-1 flex-col gap-4">
              {channel ? (
                <>
                  {fallbackNotice ? <p role="status" className="rounded-md bg-surface-raised px-3 py-2 text-sm">{fallbackNotice}</p> : null}
                  <ChannelHeader channel={channel} actions={<Button size="sm" onClick={() => setSettings(true)}><Settings /> Channel settings</Button>} />
                  <GetIdeasBox disabled={!canAsk} busy={ask.isPending} hint={hint} error={askError} running={Boolean(channel.running)} notice={notice} canAdd={channel.can_manage} onAsk={askNow} onAdd={() => setAdding(true)} />
                  <IdeaTabs key={channel.id} channel={channel} canAct={channel.can_manage} initialTab={channel === deepLinked ? wantedTab : undefined} />
                </>
              ) : (
                <EmptyState title="No channel to show" description="Nothing matches. Clear the search or switch to All." />
              )}
            </div>
          </div>
        )}
      </div>
      {settings && channel ? <ChannelSettingsDrawer channel={channel} open onOpenChange={setSettings} /> : null}
      {adding && channel ? <NewItemDialog channelId={channel.id} channelName={channel.name} onClose={() => setAdding(false)} onMade={(id) => { setAdding(false); setMade(id); }} /> : null}
      {made ? <ItemDialog id={made} onClose={() => setMade(null)} /> : null}
    </Page>
  );
}

export default BacklogPage;
