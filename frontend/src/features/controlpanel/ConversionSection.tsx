import { useState } from "react";

import { useControlConversion } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanConversion, PlanSourceRow } from "@/shared/api/generated/model";
import { Button, ErrorState, Skeleton, Tag, type TagColor } from "@/shared/ui";
import { HistoryButton } from "./ReviewLog";
import { SourceDialog } from "./SourceDialog";
import { Bar, Rows, type Col } from "./parts";
import type { Period } from "./useUiState";

const REACH: Record<string, [string, TagColor]> = { yes: ["Yes", "green"], partly: ["Partly", "amber"], no: ["No", "red"] };

/** Section 4 body: where the leads come from (counted in the period where a lead field is mapped) and the funnel behind them. */
export function ConversionBody({ motionKey, period, editing }: { motionKey: string; period: Period; editing: boolean }) {
  const query = useControlConversion(motionKey, { period });
  const [picked, setPicked] = useState<PlanSourceRow | "new" | null>(null);
  if (query.isPending) return <Skeleton className="h-32 w-full" />;
  if (query.isError || !query.data) return <ErrorState title="Conversion could not load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />;
  return (
    <>
      {editing ? <Button size="sm" className="self-start" onClick={() => setPicked("new")}>Add lead source</Button> : null}
      <Sources data={query.data} editing={editing} onEdit={setPicked} />
      <Funnel data={query.data} />
      {picked ? <SourceDialog motionKey={motionKey} source={picked === "new" ? undefined : picked} fields={query.data?.rule_fields} fixed={query.data?.rule_values} onClose={() => setPicked(null)} /> : null}
    </>
  );
}

function Sources({ data, editing, onEdit }: { data: PlanConversion; editing: boolean; onEdit: (s: PlanSourceRow) => void }) {
  const cols: Col<PlanSourceRow>[] = [
    { head: "Where the lead comes from", cell: (s) => <span className="font-medium">{s.source}</span> },
    { head: "How it is captured today", cell: (s) => s.capture_method ?? "—" },
    { head: "Reaches the CRM", cell: (s) => <Tag color={REACH[s.reaches_crm]?.[1] ?? "gray"}>{REACH[s.reaches_crm]?.[0] ?? s.reaches_crm}</Tag> },
    { head: "Leads this period", cell: (s) => (s.leads == null ? <span className="text-xs text-fg-muted">{s.counted_from ? "Counted from CRM records" : "Not counted yet"}</span> : <span className="tabular-nums">{s.leads}</span>) },
    { head: "Note", cell: (s) => <span className="text-fg-muted">{s.note ?? s.counted_from ?? ""}</span> },
    ...(editing ? [{ head: "Edit plan", cell: (s: PlanSourceRow) => <span className="flex flex-wrap gap-1"><Button variant="ghost" size="sm" onClick={() => onEdit(s)}>Edit or map</Button><HistoryButton recordId={s.id} label={s.source} /></span> }] : []),
  ];
  return (
    <>
      {data.unmapped ? <p className="text-xs text-fg-muted">{data.unmapped} of {data.sources.length} sources have no lead field mapped, so no leads are counted for them. An admin maps one under Edit plan.</p> : null}
      <Rows cols={cols} rows={data.sources} keyOf={(s) => s.id} empty="No lead sources are loaded for this motion yet." grid={editing ? "md:grid-cols-[minmax(0,1.4fr)_minmax(0,1.4fr)_minmax(0,0.8fr)_minmax(0,0.9fr)_minmax(0,1.2fr)_minmax(0,1fr)]" : "md:grid-cols-[minmax(0,1.4fr)_minmax(0,1.4fr)_minmax(0,0.8fr)_minmax(0,0.9fr)_minmax(0,1.2fr)]"} />
    </>
  );
}

function Funnel({ data }: { data: PlanConversion }) {
  const top = Math.max(1, ...data.funnel.map((s) => s.count ?? 0));
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">Funnel, {data.period_label}</h3>
      <ul className="flex flex-col gap-2">
        {data.funnel.map((s) => (
          <li key={s.label} className="grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)_auto] items-center gap-3 text-sm sm:grid-cols-[12rem_minmax(0,1fr)_auto]">
            <span>{s.label}</span>
            <Bar className="w-full" parts={[[(s.count ?? 0) / top, "fill-accent"]]} />
            <span className="tabular-nums">{s.count ?? "—"}</span>
            {s.count == null && s.note ? <span className="col-span-3 text-xs text-fg-muted">{s.note}</span> : s.note ? <span className="col-span-3 text-xs text-fg-subtle">{s.note}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
