import { useQueryClient } from "@tanstack/react-query";

import { getGetContentSequenceSettingsQueryKey, useGetContentSequenceSettings, usePutContentSequenceSettings } from "@/shared/api/generated/content/content";
import { useMe } from "@/shared/session/me";
import { Skeleton, Switch, toast } from "@/shared/ui";
import { HouseStyleCard } from "./HouseStyleCard";
import { MeasureDays } from "./MeasureDays";
import { ReadableDraftsSwitch } from "./ReadableDraftsSwitch";

type Key = "runner_on" | "agent_on" | "author_reviews_on" | "comparison_competitor_on";
const state = (on: boolean, onText: string, offText: string) => (on ? `On now: ${onText}` : `Off now: ${offText}`);

/** The Sequences page's Settings tab: the house style and the switches, each line saying what is happening NOW. Admins change them; everyone else reads. Nothing here posts or sends. */
export function SettingsTab({ showDrafts, onShowDrafts, hidden }: { showDrafts: boolean; onShowDrafts: (on: boolean) => void; hidden: number }) {
  const me = useMe();
  const settings = useGetContentSequenceSettings({ query: { staleTime: 60_000 } });
  const save = usePutContentSequenceSettings();
  const queryClient = useQueryClient();
  const isAdmin = Boolean(me.data?.is_admin);
  const toggle = async (key: Key, on: boolean, what: string) => {
    try {
      await save.mutateAsync({ data: { [key]: on } });
      await queryClient.invalidateQueries({ queryKey: getGetContentSequenceSettingsQueryKey() });
      toast.success(`${what} is ${on ? "on" : "off"}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  const data = settings.data as (typeof settings.data & { comparison_competitor_on?: boolean }) | undefined;
  const lines: { key: Key; title: string; on: boolean; hint: string }[] = data
    ? [
        { key: "runner_on", title: "Create each period's piece automatically", on: data.runner_on, hint: state(data.runner_on, "each approved sequence gets its steps and a draft piece when its period starts. Nothing is posted or sent.", "nothing is made when a period starts. Turn it on to start the daily runner.") },
        { key: "agent_on", title: "Let the agent write first drafts", on: data.agent_on ?? false, hint: state(data.agent_on ?? false, "a Draft step that names an agent is drafted in Studio. Each draft is a paid run; a person always reviews.", "Draft steps stay a task for a person. Each agent draft is a paid Studio run.") },
        { key: "author_reviews_on", title: "Author reads the agent's page draft first", on: data.author_reviews_on ?? false, hint: state(data.author_reviews_on ?? false, "Pillar pages: the author reads and edits the agent's draft, then sends it for review.", "Pillar pages: the agent's draft goes straight to the approver.") },
        { key: "comparison_competitor_on", title: "Comparison pages need a named rival", on: data.comparison_competitor_on ?? false, hint: state(data.comparison_competitor_on ?? false, "a comparison page cannot be sent for review until its author names the rival.", "a comparison page is sent for review as before.") },
      ]
    : [];
  return (
    <div className="flex flex-col gap-4">
      <HouseStyleCard />
      {settings.isLoading ? <Skeleton className="h-32" /> : null}
      {data ? (
        <section className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-3" aria-label="What runs automatically">
          <div>
            <h3 className="text-sm font-semibold">What runs automatically</h3>
            <p className="text-sm text-fg-muted">Each line says what is happening now.{isAdmin ? "" : " Only an admin changes these."}</p>
          </div>
          {lines.map((line) => (
            <div key={line.key} className="flex items-start justify-between gap-4 border-t border-line-subtle pt-3">
              <div className="min-w-0 space-y-1">
                <p className="text-sm font-medium">{line.title}</p>
                <p className="text-sm text-fg-muted">{line.hint}</p>
              </div>
              <Switch label={line.title} checked={line.on} disabled={!isAdmin || save.isPending} onChange={(on) => void toggle(line.key, on, line.title)} />
            </div>
          ))}
          {isAdmin ? <ReadableDraftsSwitch on={data.readable_drafts_on ?? false} /> : <p className="border-t border-line-subtle pt-3 text-sm text-fg-muted">Readable drafts: {data.readable_drafts_on ? "On now." : "Off now."}</p>}
          {isAdmin ? <MeasureDays /> : null}
          <div className="flex items-start justify-between gap-4 border-t border-line-subtle pt-3">
            <div className="min-w-0 space-y-1">
              <p className="text-sm font-medium">Show draft and test sequences</p>
              <p className="text-sm text-fg-muted">{showDrafts ? "On now: draft and test sequences are listed." : `Off now: ${hidden} hidden. This is your own view setting; it changes nothing for anyone else.`}</p>
            </div>
            <Switch label="Show draft and test sequences" checked={showDrafts} onChange={onShowDrafts} />
          </div>
        </section>
      ) : null}
    </div>
  );
}
