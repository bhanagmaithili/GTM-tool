import { useState } from "react";

import { useControlExperiments } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanExperiment } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { DECISIONS, ExperimentDialog } from "./ExperimentDialog";
import { Rows, type Col } from "./parts";
import { HistoryButton } from "./ReviewLog";

const STATUS: Record<string, string> = { planned: "Planned", running: "Running", ended: "Ended, to decide", decided: "Decided" };
const num = (v?: number | null) => (v == null ? "No source yet" : String(v));
const label = (decision?: string | null) => DECISIONS.find((d) => d.value === decision)?.label ?? "";

/** A motion's experiments: hypothesis, change, dates, metric, result and decision, with a history on each. Adding and editing follow Edit plan. */
export function ExperimentsSection({ motionKey, channels, editing }: { motionKey: string; channels: PlanChannelRow[]; editing: boolean }) {
  const query = useControlExperiments(motionKey);
  const [dialog, setDialog] = useState<{ experiment?: PlanExperiment } | null>(null);
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError) return <ErrorState title="Experiments could not load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />;
  const rows = query.data ?? [];
  const cols: Col<PlanExperiment>[] = [
    { head: "Hypothesis", cell: (e) => <span className="font-medium">{e.name ?? e.hypothesis}{e.name ? <span className="block text-xs font-normal text-fg-muted">{e.hypothesis}</span> : null}{e.change ? <span className="block text-xs font-normal text-fg-muted">Change: {e.change}</span> : null}{e.channel ? <span className="block text-xs font-normal text-fg-muted">{e.channel}</span> : null}</span> },
    { head: "Groups", cell: (e) => (e.group_values?.length ? <span>{e.group_values.map((g) => <span key={g.label} className="block text-xs"><span className="font-medium">{g.label}</span>: {num(g.sessions)} sessions{e.crm_measure ? `, ${num(g.crm)} demo leads` : ""}</span>)}</span> : <span className="text-fg-subtle">—</span>) },
    { head: "Dates", cell: (e) => (e.starts_on || e.ends_on ? `${e.starts_on ? formatDate(e.starts_on) : "?"} to ${e.ends_on ? formatDate(e.ends_on) : "?"}` : "—") },
    { head: "Metric and owner", cell: (e) => <span>{e.metric ?? "—"}<span className="block text-xs text-fg-muted">{e.owner?.name ?? "No owner"}</span></span> },
    { head: "Result", cell: (e) => e.result ?? <span className="text-fg-subtle">Not yet</span> },
    { head: "Decision", cell: (e) => <span>{label(e.decision) || STATUS[e.status]}<span className="block text-xs text-fg-muted">{e.decision ? STATUS[e.status] : ""}</span></span> },
    { head: "History", cell: (e) => <span className="flex flex-wrap gap-1">{editing ? <Button variant="ghost" size="sm" onClick={() => setDialog({ experiment: e })}>Edit or decide</Button> : null}<HistoryButton recordId={e.id} label="this experiment" /></span> },
  ];
  return (
    <>
      {editing ? <Button size="sm" className="self-start" onClick={() => setDialog({})}>Add experiment</Button> : null}
      <Rows cols={cols} rows={rows} keyOf={(e) => e.id} empty="No experiments yet. Choose Edit plan, then Add experiment, to write down what you want to test." grid="md:grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)]" />
      {dialog ? <ExperimentDialog motionKey={motionKey} channels={channels} experiment={dialog.experiment} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
