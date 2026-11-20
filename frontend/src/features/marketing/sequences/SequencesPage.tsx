import { useQueryClient } from "@tanstack/react-query";
import { Plus, Repeat } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { getListContentSequencesQueryKey, getListSequenceRowsQueryKey, useListSequenceRows, usePauseContentSequence } from "@/shared/api/generated/content/content";
import type { SequencePageRow } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/shared/ui";
import { NewSequenceDialog } from "./NewSequenceDialog";
import { SequenceDetail } from "./SequenceDetail";
import { SequenceRowCard } from "./SequenceRowCard";
import { SettingsTab } from "./SettingsTab";
import { TemplatePicker } from "./TemplatePicker";

const MINUTE = 60_000;
const SHOW_KEY = "marketing.sequences.show_drafts";

function readShow(): boolean {
  try {
    return window.localStorage.getItem(SHOW_KEY) === "1";
  } catch {
    return false;
  }
}

function Chip({ count, label, tone }: { count: number; label: string; tone: string }) {
  return <span className={`rounded-full border px-3 py-1 text-sm font-medium ${tone}`}>{count} {label}</span>;
}

function Group({ title, subtitle, rows, onEdit, onPause }: { title: string; subtitle: string; rows: SequencePageRow[]; onEdit: (id: string) => void; onPause: (row: SequencePageRow) => void }) {
  if (rows.length === 0) return null;
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        <p className="text-sm text-fg-muted">{subtitle}</p>
      </div>
      <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line bg-surface">
        {rows.map((row) => <SequenceRowCard key={row.id} row={row} onEdit={() => onEdit(row.id)} onPause={() => onPause(row)} />)}
      </ul>
    </section>
  );
}

/** Marketing's Sequences: where each sequence stands this period, in two groups (needs a person, on track), with Take action opening the exact item. My day and Review & send are where the work is done; nothing here posts or sends. */
export function SequencesPage() {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [fromTemplate, setFromTemplate] = useState(false);
  const [showDrafts, setShowDrafts] = useState(readShow);
  const [params] = useSearchParams();
  const channelFilter = params.get("channel");  // from the My day review-load card
  const queryClient = useQueryClient();
  const rows = useListSequenceRows({ query: { staleTime: MINUTE } });
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  const pause = usePauseContentSequence();
  const refresh = () => {
    for (const key of [getListSequenceRowsQueryKey(), getListContentSequencesQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const openMade = async (id: string, close: () => void) => {
    await queryClient.refetchQueries({ queryKey: getListSequenceRowsQueryKey() });
    close();
    setOpen(id);
  };
  const setShow = (on: boolean) => {
    setShowDrafts(on);
    try {
      window.localStorage.setItem(SHOW_KEY, on ? "1" : "0");
    } catch {
      /* a private window: the choice just is not remembered */
    }
  };
  const doPause = async (row: SequencePageRow) => {
    try {
      await pause.mutateAsync({ sequenceId: row.id });
      toast.success("Paused");
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };
  const data = rows.data;
  const visible = (data?.rows ?? []).filter((row) => (!channelFilter || row.channel === channelFilter) && (showDrafts || (row.group !== "hidden" && !row.is_test)));
  const needs = visible.filter((row) => row.group === "needs_person");
  const onTrack = visible.filter((row) => row.group === "on_track");
  const drafts = visible.filter((row) => row.group === "hidden");

  return (
    <Page>
      <PageHeader
        icon={<IconMark><Repeat /></IconMark>}
        title="Sequences"
        description="A sequence makes one piece for a channel every period, and every piece goes through the same steps. Where a person has the next step, Take action opens the exact item to do it."
        actions={
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setFromTemplate(true)}>New from template</Button>
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}><Plus /> New sequence</Button>
          </div>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <Tabs defaultValue="sequences">
          <TabsList>
            <TabsTrigger value="sequences">Sequences</TabsTrigger>
            <TabsTrigger value="settings">Settings</TabsTrigger>
          </TabsList>
          <TabsContent value="sequences" className="mt-4 flex flex-col gap-4">
            {data ? (
              <div className="flex flex-wrap gap-2" aria-label="Summary">
                <Chip count={data.late} label="late" tone="border-danger text-danger" />
                <Chip count={data.waiting} label="waiting on a person" tone="border-warning text-warning" />
                <Chip count={data.on_track} label="on track" tone="border-success text-success" />
              </div>
            ) : null}
            {channelFilter ? <p className="text-sm text-fg-muted">Showing the sequences on {channelFilter}. <Link to="/marketing/sequences" className="underline">Show all</Link></p> : null}
            {rows.isLoading ? (
              <div className="flex flex-col gap-2" aria-busy="true">{[0, 1, 2].map((n) => <Skeleton key={n} className="h-24" />)}</div>
            ) : rows.error || !data ? (
              <ErrorState title="Could not load the sequences" description="Try again." action={<Button size="sm" onClick={() => void rows.refetch()}>Retry</Button>} />
            ) : visible.length === 0 ? (
              <EmptyState title="No sequences yet" description="Make one from a template or start empty." />
            ) : (
              <>
                <Group title="Needs a person" subtitle={`${needs.length} of ${visible.length - drafts.length} sequences · opens the item where it is done`} rows={needs} onEdit={setOpen} onPause={(row) => void doPause(row)} />
                <Group title="On track" subtitle={`${onTrack.length} of ${visible.length - drafts.length} sequences · nothing for you to do`} rows={onTrack} onEdit={setOpen} onPause={(row) => void doPause(row)} />
                <Group title="Draft and test sequences" subtitle={`${drafts.length} shown because you turned them on in Settings`} rows={drafts} onEdit={setOpen} onPause={(row) => void doPause(row)} />
                {!showDrafts && data.hidden > 0 ? <p className="text-sm text-fg-muted">{data.hidden} draft and test sequence{data.hidden === 1 ? " is" : "s are"} hidden (show them under Settings).</p> : null}
              </>
            )}
          </TabsContent>
          <TabsContent value="settings" className="mt-4">
            <SettingsTab showDrafts={showDrafts} onShowDrafts={setShow} hidden={data?.hidden ?? 0} />
          </TabsContent>
        </Tabs>
      </div>
      {adding ? <NewSequenceDialog team={team.data} onClose={() => setAdding(false)} onMade={(id) => void openMade(id, () => setAdding(false))} /> : null}
      {fromTemplate ? <TemplatePicker onClose={() => setFromTemplate(false)} onMade={(id) => void openMade(id, () => setFromTemplate(false))} /> : null}
      {open ? <SequenceDetail key={open} id={open} team={team.data} onClose={() => { setOpen(null); refresh(); }} /> : null}
    </Page>
  );
}

export default SequencesPage;
