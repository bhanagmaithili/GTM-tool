import { Link } from "react-router-dom";

import type { PlanChannelRow, PlanItemRow, PlanMotionHeader, PlanOverview } from "@/shared/api/generated/model";
import { Card, CardBody, CardHeader, EmptyState } from "@/shared/ui";
import { ChannelFilter, ChannelsTable, useGroup } from "./ChannelsSection";
import { NoChannelNote, RhythmNote } from "./GridCells";
import { AssuranceReport } from "./AssuranceReport";
import { FridaySummary } from "./FridaySummary";
import { UnassignedQueue } from "./UnassignedQueue";
import type { Period } from "./useUiState";
import { CountsText, DueDate, Rows, VerdictPill, type Col } from "./parts";

const path = (key: string) => `/marketing/control/${key}`;

function Standing({ motions, periodText }: { motions: PlanMotionHeader[]; periodText: string }) {
  const cols: Col<PlanMotionHeader>[] = [
    { head: "Motion", cell: (m) => <Link to={path(m.key)} className="font-medium text-fg hover:underline">{m.letter ? `${m.letter}. ` : ""}{m.name}</Link> },
    { head: "Lead", cell: (m) => m.leads.map((l) => l.name).join(", ") || m.lead_note || "—" },
    { head: "Is it working?", cell: (m) => <span className="flex flex-col items-start gap-0.5"><VerdictPill verdict={m.verdict} label={m.verdict_label} />{m.verdict_reason ? <span className="text-xs text-fg-muted">{m.verdict_reason}</span> : null}</span> },
    { head: `Items, ${periodText}`, cell: (m) => <CountsText counts={m.counts} /> },
    { head: "Headline result", cell: (m) => m.headline ?? <span className="text-fg-subtle">No result yet</span> },
    { head: "", cell: (m) => <Link to={path(m.key)} className="text-xs font-medium text-accent hover:underline">Open</Link> },
  ];
  return <Rows cols={cols} rows={motions} keyOf={(m) => m.key} empty="No motions yet." grid="md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_3rem]" />;
}

function ItemRow({ i, late }: { i: PlanItemRow; late?: boolean }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 border-b border-line-subtle pb-2 text-sm last:border-0">
      <div className="min-w-0">
        <div className="font-medium">{i.title}</div>
        <div className="text-xs text-fg-muted">{[i.motion_name, i.channel].filter(Boolean).join(" · ")}</div>
      </div>
      <div className="flex items-center gap-3 text-xs text-fg-muted"><span>{i.owner?.name ?? "—"}</span><DueDate value={i.due_at} late={late} /></div>
    </div>
  );
}

/** A long list read by owner: who has how many, and under each owner what each task holds up (its channel). */
function GroupedItems({ items, late }: { items: PlanItemRow[]; late?: boolean }) {
  const by = new Map<string, PlanItemRow[]>();
  for (const i of items) by.set(i.owner?.name ?? "No owner", [...(by.get(i.owner?.name ?? "No owner") ?? []), i]);
  return (
    <>
      {[...by.entries()].sort((a, b) => b[1].length - a[1].length).map(([owner, list]) => {
        const channels = [...new Set(list.map((i) => i.channel).filter(Boolean))];
        return (
          <details key={owner} className="rounded-md border border-line-subtle p-2" open={by.size <= 3}>
            <summary className="cursor-pointer text-sm font-medium">{owner} ({list.length}){channels.length ? <span className="ml-2 text-xs font-normal text-fg-muted">holding up {channels.slice(0, 4).join(", ")}{channels.length > 4 ? ` and ${channels.length - 4} more` : ""}</span> : null}</summary>
            <div className="mt-2 flex flex-col gap-2">{list.map((i) => <ItemRow key={i.id} i={i} late={late} />)}</div>
          </details>
        );
      })}
    </>
  );
}

function ItemList({ title, items, late, grouped }: { title: string; items: PlanItemRow[]; late?: boolean; grouped?: boolean }) {
  return (
    <Card>
      <CardHeader title={`${title} (${items.length})`} />
      <CardBody className="flex flex-col gap-2">
        {items.length === 0 ? <p className="text-sm text-fg-muted">Nothing here.</p> : grouped && items.length > 8 ? <GroupedItems items={items} late={late} /> : items.map((i) => <ItemRow key={i.id} i={i} late={late} />)}
      </CardBody>
    </Card>
  );
}

export function OverviewTab({ data, periodText, period }: { data: PlanOverview; periodText: string; period: Period }) {
  const [group, setGroup] = useGroup();
  const channels: PlanChannelRow[] = data.channels;
  if (!data.plan_loaded) {
    return <EmptyState title="The plan is not loaded yet" description="Motions, channels and their owners are loaded by an admin from the plan file. Until then there is nothing to show here." />;
  }
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader title="Where each motion stands" />
        <CardBody><Standing motions={data.motions} periodText={periodText} /></CardBody>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <ItemList title="Waiting for approval" items={data.needs_approval} />
        <ItemList title="Overdue" items={data.overdue} late grouped />
      </div>
      <FridaySummary period={period} />
      <UnassignedQueue />
      <Card>
        <CardHeader title={`All channels across motions (${channels.length})`} />
        <CardBody className="flex flex-col gap-3">
          <ChannelFilter rows={channels} value={group} onChange={setGroup} />
          <ChannelsTable rows={channels} group={group} period={periodText} showMotion />
          <NoChannelNote count={data.tasks_no_channel} />
          <RhythmNote rows={channels} />
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Load by owner" />
        <CardBody>
          {data.load.length === 0 ? <p className="text-sm text-fg-muted">Nobody has open action items yet.</p> : (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {data.load.map((l) => (
                <div key={l.owner.id} className="rounded-md border border-line-subtle p-3">
                  <div className="font-medium">{l.owner.name}</div>
                  <div className="text-xs text-fg-muted">{l.open} open{l.overdue ? <>, <span className="font-medium text-red-600">{l.overdue} overdue</span></> : ""}</div>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
      <AssuranceReport />
    </div>
  );
}
