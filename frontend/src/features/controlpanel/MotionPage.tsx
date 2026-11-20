import { useEffect, useState } from "react";

import { useControlMotion } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanItemRow, PlanMotionPage, PlanTileRow } from "@/shared/api/generated/model";
import { formatDateTime, formatDay } from "@/shared/lib/format";
import { cn } from "@/shared/lib/cn";
import { Button, Card, CardBody, ErrorState, Skeleton } from "@/shared/ui";
import { AuditsSection } from "./AuditsSection";
import { ChannelFilter, ChannelsTable, useGroup } from "./ChannelsSection";
import { NoChannelNote, RhythmNote } from "./GridCells";
import { ConversionBody } from "./ConversionSection";
import { ChannelDialog, StateDialog } from "./ChannelDialogs";
import { ExperimentsSection } from "./ExperimentsSection";
import { ItemDialog } from "./ItemDialog";
import { PostedDialog } from "./PostedDialog";
import { ReportBody } from "./ReportBody";
import { MotionDialog } from "./MotionDialog";
import { HistoryButton, ReviewLog } from "./ReviewLog";
import { isStale } from "./stale";
import { LastSynced } from "@/features/settings/integrations/GoogleSyncCard";
import { TilesEditor } from "./TilesEditor";
import { VerdictControl } from "./VerdictControl";
import { Bar, Chips, DueDate, ItemStatus, Rows, type Col } from "./parts";
import { Section, sectionDomId } from "./Section";
import { usePersisted, type Period } from "./useUiState";

const SOURCE_LABEL: Record<string, string> = { audit_finding: "an audit finding", sequence: "a sequence", checklist: "a checklist" };
const SECTIONS = [
  { id: "results", title: "1. Results" }, { id: "channels", title: "2. Channels" }, { id: "items", title: "3. Action items" }, { id: "conversion", title: "4. Conversion" }, { id: "audits", title: "5. Audits" }, { id: "experiments", title: "6. Experiments" }, { id: "log", title: "7. Review log" }, { id: "report", title: "8. Report" },
] as const;

function Tiles({ tiles }: { tiles: PlanTileRow[] }) {
  if (tiles.length === 0) return <p className="text-sm text-fg-muted">No results tiles are set up for this motion yet. They are fed from execution and connected tools once an admin configures them.</p>;
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {tiles.map((t) => (
        <div key={t.id} className="rounded-md border border-line-subtle p-3" title={t.source ? `${t.source}${t.as_of ? `, as of ${formatDateTime(t.as_of)}` : ""}` : undefined}>
          <div className="text-xs text-fg-muted">{t.label}</div>
          <div className={t.value == null ? "mt-1 text-sm text-fg-muted" : "mt-1 text-xl font-semibold tabular-nums"}>{t.value ?? (t.bound ? "No value yet" : "No source yet")}</div>
          {t.value == null && t.source ? <div className="text-xs text-fg-muted">{t.source}</div> : null}
          {t.value != null && t.as_of ? <div className="text-xs text-fg-muted">{t.source ? `${t.source}, ` : ""}as of {formatDay(t.as_of)}{isStale(t.as_of) ? <span className="ml-1 font-medium text-amber-700 dark:text-amber-400">(stale: older than last week)</span> : null}</div> : null}
          <div className="text-xs text-fg-muted">{t.target != null ? `Target ${t.target}` : t.context ?? ""}</div>
          {t.progress != null ? <Bar className="mt-2 w-full" parts={[[t.progress, "fill-accent"]]} /> : null}
        </div>
      ))}
    </div>
  );
}

function Header({ page, periodLabel, editing, onEdit }: { page: PlanMotionPage; periodLabel: string; editing: boolean; onEdit: () => void }) {
  const h = page.header;
  const border = h.verdict === "working" ? "border-l-green-500" : h.verdict === "too_early" ? "border-l-amber-500" : h.verdict === "not_working" ? "border-l-red-500" : "border-l-line";
  return (
    <Card>
      <CardBody className="grid gap-4 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h2 className="text-lg font-semibold">{h.letter ? `${h.letter}. ` : ""}{h.name}</h2>
          {h.purpose ? <p className="text-sm text-fg-muted">{h.purpose}</p> : null}
          <p className="text-sm"><span className="text-fg-muted">Motion lead: </span>{h.leads.map((l) => l.name).join(", ") || h.lead_note || "Not set"}</p>
          <p className="text-sm"><span className="text-fg-muted">Goal: </span>{h.goal ?? "Not set"}</p>
          <p className="text-xs text-fg-muted">Period shown: {periodLabel}</p>
          {editing ? <span className="flex gap-2"><Button size="sm" onClick={onEdit}>Change lead, goal or purpose</Button><HistoryButton recordId={page.header.id} label={h.name} /></span> : null}
        </div>
        <div className={cn("flex flex-col gap-1.5 rounded-md border border-line-subtle border-l-4 p-3", border)}>
          <span className="text-xs font-medium text-fg-muted">Is it working?</span>
          <VerdictControl header={h} />
        </div>
      </CardBody>
    </Card>
  );
}

export function MotionPage({ motionKey, period, periodText }: { motionKey: string; period: Period; periodText: string }) {
  const query = useControlMotion(motionKey, { period });
  const [open, setOpen] = usePersisted<Record<string, boolean>>(`collapse:${motionKey}`, {});
  const [group, setGroup] = useGroup();
  const [owner, setOwner] = useState("all");
  const editing = true;  // one place to change everything: each row and section has its own button, there is no page-wide edit mode
  const [dialog, setDialog] = useState<"motion" | "channel" | "item" | "posted" | null>(null);
  const [picked, setPicked] = useState<PlanChannelRow | PlanItemRow | null>(null);
  const [stateOf, setStateOf] = useState<PlanChannelRow | null>(null);
  const [tilesOpen, setTilesOpen] = useState(false);
  useEffect(() => { setGroup("all"); setOwner("all"); }, [motionKey, setGroup]);
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError || !query.data) return <ErrorState title="This motion could not load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />;
  const page = query.data;
  const isOpen = (id: string) => open[id] !== false;
  const toggle = (id: string) => setOpen({ ...open, [id]: !isOpen(id) });
  const all = (value: boolean) => setOpen(Object.fromEntries(SECTIONS.map((s) => [s.id, value])));
  const jump = (id: string) => {
    setOpen({ ...open, [id]: true });
    window.setTimeout(() => document.getElementById(sectionDomId(id))?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  };
  const items = owner === "all" ? page.items : page.items.filter((i) => i.owner?.id === owner);
  const itemCols: Col<PlanItemRow>[] = [
    { head: "Action item", cell: (i) => <span className="font-medium">{i.title}{i.channel ? <span className="block text-xs font-normal text-fg-muted">{i.channel}</span> : null}{i.source !== "person" ? <span className="block text-xs font-normal text-fg-muted">From {SOURCE_LABEL[i.source ?? ""] ?? i.source}{i.source_ref ? `: ${i.source_ref}` : ""}</span> : null}{i.recurrence_label ? <span className="block text-xs font-normal text-fg-muted">{i.recurrence_label}</span> : null}{i.campaign_name ? <span className="block text-xs font-normal text-fg-muted">Linked: {i.campaign_name}</span> : null}{i.published_link ? <a className="block text-xs font-normal text-accent underline" href={i.published_link} target="_blank" rel="noreferrer">Posted: {i.published_link}</a> : null}</span> },
    { head: "Owner", cell: (i) => i.owner?.name ?? (i.owner_role_label ? `Unassigned (${i.owner_role_label})` : "—") },
    { head: "Due", cell: (i) => <DueDate value={i.due_at} late={i.overdue} /> },
    { head: "Status", cell: (i) => <ItemStatus item={i} /> },
    { head: "Approver", cell: (i) => i.approver?.name ?? (i.approver_role_label ? `Unassigned (${i.approver_role_label})` : <span className="text-fg-subtle">None</span>) },
    ...(editing ? [{ head: "Change", cell: (i: PlanItemRow) => <span className="flex flex-wrap gap-1"><Button variant="ghost" size="sm" onClick={() => { setPicked(i); setDialog("item"); }}>Edit or re-date</Button>{i.status === "done" ? null : <Button variant="ghost" size="sm" onClick={() => { setPicked(i); setDialog("posted"); }}>Mark as posted</Button>}<HistoryButton recordId={i.id} label={i.title} /></span> }] : []),
  ];
  const channelActions = (r: PlanChannelRow) => (
    <span className="flex flex-wrap gap-1">
      <Button variant="ghost" size="sm" onClick={() => { setPicked(r); setDialog("channel"); }}>Edit channel</Button>
      <Button variant="ghost" size="sm" onClick={() => setStateOf(r)}>Park or restart</Button>
      <HistoryButton recordId={r.id} label={r.name} />
    </span>
  );
  const close = () => { setDialog(null); setPicked(null); };
  return (
    <div className="flex flex-col gap-4">
      <Header page={page} periodLabel={page.period_label} editing={editing} onEdit={() => setDialog("motion")} />
      <div className="sticky top-0 z-10 -mx-1 flex flex-wrap items-center gap-2 border-b border-line bg-surface/95 px-1 py-2 backdrop-blur" role="navigation" aria-label="Jump to a section">
        {SECTIONS.map((s) => <Button key={s.id} variant="ghost" size="sm" onClick={() => jump(s.id)}>{s.title}</Button>)}
        <span className="ml-auto flex flex-wrap gap-1.5">
          <Button variant="ghost" size="sm" onClick={() => all(false)}>Collapse all</Button>
          <Button variant="ghost" size="sm" onClick={() => all(true)}>Expand all</Button>
        </span>
      </div>
      <Section id="results" title="1. Results against target" count={`${page.tiles.length} tiles`} subtitle="Fed automatically from execution and connected tools." open={isOpen("results")} onToggle={() => toggle("results")}>
        {editing ? <Button size="sm" className="self-start" onClick={() => setTilesOpen(true)}>Edit tiles and numbers</Button> : null}
        <LastSynced />
        <Tiles tiles={page.tiles} />
      </Section>
      <Section id="channels" title="2. The plan, every channel in this motion" count={`${page.channels.length} channels`} subtitle="One row per channel from the Marketing Engine plan, including the ones not started or parked." open={isOpen("channels")} onToggle={() => toggle("channels")}>
        <ChannelFilter rows={page.channels} value={group} onChange={setGroup} />
        {editing ? <Button size="sm" className="self-start" onClick={() => { setPicked(null); setDialog("channel"); }}>Add channel</Button> : null}
        <ChannelsTable rows={page.channels} group={group} period={periodText} actions={channelActions} />
        <NoChannelNote count={page.tasks_no_channel} />
        <RhythmNote rows={page.channels} />
      </Section>
      <Section id="items" title="3. Execution, action items" count={`${page.items.length} items`} subtitle="Overdue items and anything needing approval will also appear in Raghav's My day." open={isOpen("items")} onToggle={() => toggle("items")}>
        {editing ? <Button size="sm" className="self-start" onClick={() => { setPicked(null); setDialog("item"); }}>Add action item</Button> : null}
        <Chips label="Filter action items by owner" options={[{ value: "all", label: "All" }, ...page.owners.map((o) => ({ value: o.id, label: o.name }))]} value={owner} onChange={setOwner} />
        <Rows cols={itemCols} rows={items} keyOf={(i) => i.id} empty="No action items filed under this motion yet." grid="md:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))]" />
      </Section>
      <Section id="conversion" title="4. Conversion, how this motion's leads are captured and tracked" subtitle="Leads are counted from the lead intake by the field an admin maps to each source." open={isOpen("conversion")} onToggle={() => toggle("conversion")}>
        <ConversionBody motionKey={motionKey} period={period} editing={editing} />
      </Section>
      <Section id="audits" title="5. Audits, what the checks found" subtitle="Run an audit and its findings become action items for the channel owner. Nothing is sent." open={isOpen("audits")} onToggle={() => toggle("audits")}>
        <AuditsSection motionKey={motionKey} />
      </Section>
      <Section id="experiments" title="6. Experiments, what we are testing" subtitle="Hypothesis, change, dates, metric, result and decision." open={isOpen("experiments")} onToggle={() => toggle("experiments")}>
        <ExperimentsSection motionKey={motionKey} channels={page.channels} editing={editing} />
      </Section>
      <Section id="log" title="7. Review log, what we changed and why" subtitle="Verdicts and plan changes, newest first. Entries by the System are data loads." open={isOpen("log")} onToggle={() => toggle("log")}>
        <ReviewLog motionKey={motionKey} />
      </Section>
      <Section id="report" title="8. Report, what this motion's report says" subtitle="Choose what it holds and who it is for. It is read here; nothing is sent." open={isOpen("report")} onToggle={() => toggle("report")}>
        <ReportBody motionKey={motionKey} period={period} editing={editing} />
      </Section>
      {dialog === "motion" ? <MotionDialog header={page.header} onClose={close} /> : null}
      {dialog === "channel" ? <ChannelDialog motionKey={motionKey} states={page.states ?? []} worksIn={page.works_in ?? []} tools={page.tool_options ?? []} measured={page.measured_options ?? []} channel={(picked as PlanChannelRow | null) ?? undefined} onClose={close} /> : null}
      {dialog === "posted" ? <PostedDialog motionKey={motionKey} item={picked as PlanItemRow} onClose={close} /> : null}
      {dialog === "item" ? <ItemDialog motionKey={motionKey} channels={page.channels} item={(picked as PlanItemRow | null) ?? undefined} onClose={close} /> : null}
      {tilesOpen ? <TilesEditor motionKey={motionKey} onClose={() => setTilesOpen(false)} /> : null}
      {stateOf ? <StateDialog channel={stateOf} states={page.states ?? []} onClose={() => setStateOf(null)} /> : null}
    </div>
  );
}
