import { Plus, Repeat } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { getGetContentSequenceSettingsQueryKey, getListContentSequencesQueryKey, useGetContentSequenceSettings, useListContentSequences, usePutContentSequenceSettings } from "@/shared/api/generated/content/content";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { useQueryClient } from "@tanstack/react-query";
import { kindLabel } from "../review/pieces";
import { MeasureDays } from "./MeasureDays";
import { NewSequenceDialog } from "./NewSequenceDialog";
import { ReadableDraftsSwitch } from "./ReadableDraftsSwitch";
import { TemplatePicker } from "./TemplatePicker";
import { rhythmText, SEQ_STATUS } from "./sequences";
import { RunsInProgress } from "./RunsInProgress";
import { SequenceDetail } from "./SequenceDetail";
import { HouseStyleCard } from "./HouseStyleCard";

const MINUTE = 60_000;

/** Marketing's Sequences: repeating content jobs. An approved sequence gets tasks and a draft piece each period once an admin turns the runner on. Nothing is posted or sent. */
export function SequencesPage() {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [fromTemplate, setFromTemplate] = useState(false);
  const me = useMe();
  const [params] = useSearchParams();
  const channelFilter = params.get("channel");  // from the My day review-load card
  const queryClient = useQueryClient();
  // A new sequence: the list is current before its drawer opens, so closing the drawer shows the new draft too.
  const openMade = async (id: string, close: () => void) => {
    await queryClient.refetchQueries({ queryKey: getListContentSequencesQueryKey() });
    close();
    setOpen(id);
  };
  const sequences = useListContentSequences(undefined, { query: { staleTime: MINUTE } });
  const settings = useGetContentSequenceSettings({ query: { staleTime: MINUTE } });
  const saveSettings = usePutContentSequenceSettings();
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  const toggle = async (key: "runner_on" | "agent_on" | "author_reviews_on" | "comparison_competitor_on", on: boolean) => {
    const what = key === "runner_on" ? "The daily runner" : key === "agent_on" ? "Agent drafting" : key === "comparison_competitor_on" ? "Comparison pages need a competitor" : "Author reads the agent's page draft first";
    try {
      await saveSettings.mutateAsync({ data: { [key]: on } });
      await queryClient.invalidateQueries({ queryKey: getGetContentSequenceSettingsQueryKey() });
      toast.success(`${what} is ${on ? "on" : "off"}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Repeat />
          </IconMark>
        }
        title="Sequences"
        description="Repeating content jobs, like a weekly post: the steps, who does each, and who approves it. Where an agent is set up it drafts; a person approves each piece and makes it live."
        actions={
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setFromTemplate(true)}>
              New from template
            </Button>
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> New sequence
            </Button>
          </div>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <HouseStyleCard />
        {me.data?.is_admin && settings.data ? (
          <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-sm font-medium">Daily runner</p>
                <p className="text-sm text-fg-muted">When on, each approved sequence gets its tasks and a draft piece when a period starts. Off until you turn it on. It never posts or sends anything.</p>
              </div>
              <Switch label="Daily runner" checked={settings.data.runner_on} disabled={saveSettings.isPending} onChange={(on) => void toggle("runner_on", on)} />
            </div>
            <div className="flex items-start justify-between gap-3 border-t border-line-subtle pt-3">
              <div className="min-w-0">
                <p className="text-sm font-medium">Agent drafting</p>
                <p className="text-sm text-fg-muted">
                  When on, a Draft step that names an agent is drafted in Studio and lands in Review &amp; send for the approver. Every draft is a Studio run and spends tokens, so it is off until you turn it on. Otherwise the step stays a task for a person.
                </p>
                {!settings.data.agent_ready ? <p className="text-sm text-warning">The two Studio slots (Marketing content pipeline, Content sequence run) are not both on yet. Switch them on in Settings → Agents &amp; Workflows.</p> : null}
              </div>
              <Switch label="Agent drafting" checked={settings.data.agent_on ?? false} disabled={saveSettings.isPending} onChange={(on) => void toggle("agent_on", on)} />
            </div>
            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1">
                <p className="text-sm font-medium">Author reads the agent's page draft first</p>
                <p className="text-sm text-fg-muted">
                  Pillar pages only. When on, the agent's draft of a page lands with its author as a draft of their own: they can edit it or type over it, and it goes on to the approval steps only when they press Send for review. Off: it goes straight to the approver. Nothing is posted or sent.
                </p>
              </div>
              <Switch label="Author reads the agent's page draft first" checked={settings.data.author_reviews_on ?? false} disabled={saveSettings.isPending} onChange={(on) => void toggle("author_reviews_on", on)} />
            </div>
            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1">
                <p className="text-sm font-medium">Comparison pages need a competitor</p>
                <p className="text-sm text-fg-muted">
                  Comparison pages only. When on, a comparison page can't be sent for review until its author has named the competitor it compares us with. Off: it is sent as before. Nothing is posted or sent.
                </p>
              </div>
              <Switch label="Comparison pages need a competitor" checked={(settings.data as typeof settings.data & { comparison_competitor_on?: boolean }).comparison_competitor_on ?? false} disabled={saveSettings.isPending} onChange={(on) => void toggle("comparison_competitor_on", on)} />
            </div>
            <ReadableDraftsSwitch on={settings.data.readable_drafts_on ?? false} />
            <MeasureDays />
          </div>
        ) : null}
        {channelFilter ? (
          <p className="text-sm text-fg-muted">
            Showing the sequences on {channelFilter}. <Link to="/marketing/sequences" className="underline">Show all</Link>
          </p>
        ) : null}
        <RunsInProgress onOpen={setOpen} />
        {sequences.isLoading ? (
          <Skeleton className="h-48" />
        ) : sequences.error || !sequences.data ? (
          <ErrorState title="Couldn't load the sequences" />
        ) : sequences.data.length === 0 ? (
          <EmptyState title="No sequences yet" description="Start one with New sequence: a weekly post, a monthly newsletter." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line bg-surface">
            {sequences.data.filter((sequence) => !channelFilter || sequence.channel === channelFilter).map((sequence) => {
              const status = SEQ_STATUS[sequence.status] ?? { label: sequence.status, color: "gray" as const };
              return (
                <li key={sequence.id}>
                  <button type="button" onClick={() => setOpen(sequence.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{sequence.name}</span>
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm text-fg-muted">
                      {kindLabel(sequence.piece_kind)}
                      {sequence.channel ? ` · ${sequence.channel}` : ""} · {rhythmText(sequence.rhythm, sequence.interval_days)} · {sequence.steps} step{sequence.steps === 1 ? "" : "s"}
                      {sequence.next_due ? ` · next ${formatDate(sequence.next_due)}` : ""}
                      {sequence.last_run ? ` · last period ${formatDate(sequence.last_run)}` : ""}
                      {sequence.approver ? ` · approver ${sequence.approver.name}` : ""}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? (
        <NewSequenceDialog
          team={team.data}
          onClose={() => setAdding(false)}
          onMade={(id) => void openMade(id, () => setAdding(false))}
        />
      ) : null}
      {fromTemplate ? (
        <TemplatePicker
          onClose={() => setFromTemplate(false)}
          onMade={(id) => void openMade(id, () => setFromTemplate(false))}
        />
      ) : null}
      {open ? <SequenceDetail key={open} id={open} team={team.data} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default SequencesPage;
