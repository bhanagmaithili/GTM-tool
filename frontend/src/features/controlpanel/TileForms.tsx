import { useState } from "react";

import { useControlAddTile, useControlChangeTile, useControlEnterTileValue } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanTileConfig } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { Choice, dayOf, problem, useRefreshPlan } from "./forms";

type Kind = "manual" | "metric" | "asset_metric" | "ads_spend" | "crm_record";
const LABELS: Record<string, string> = { manual: "Typed number", metric: "Outside-tool number (by metric key)", asset_metric: "Asset metrics uploads", ads_spend: "Ad spend (ads exports)", crm_record: "CRM records (counted for you)" };
const REF_HELP: Record<string, string> = { metric: "Metric key, e.g. recotap_engaged", asset_metric: "Metric name, e.g. clicks", ads_spend: "linkedin, reddit, or empty for all" };

/** Add a tile or change one: its label, where its number comes from, its target and window. */
export function TileForm({ motionKey, tile, kinds, readers = {}, eventReaders = [], events = [], sourceReaders = [], leadSources = [], onClose }: { motionKey: string; tile?: PlanTileConfig; kinds: Record<string, string>; readers?: Record<string, string>; eventReaders?: string[]; events?: { id: string; name: string; starts?: string | null }[]; sourceReaders?: string[]; leadSources?: { id: string; name: string; rule?: string | null }[]; onClose: () => void }) {
  const [f, setF] = useState({ label: tile?.label ?? "", kind: tile?.source_kind ?? "manual", ref: tile?.source_ref ?? "", target: tile?.target?.toString() ?? "", context: tile?.context ?? "", window: tile?.window_days?.toString() ?? "" });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddTile();
  const change = useControlChangeTile();
  const reader = f.ref.split(":")[0];
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  /** A new kind starts with an empty source: a key that belonged to the old kind (a metric key) must not stay selected under CRM records. */
  const changeKind = (v: string) => setF({ ...f, kind: v, ref: v === tile?.source_kind ? (tile.source_ref ?? "") : "" });
  const options = Object.keys(kinds).filter((k) => k in LABELS || k === tile?.source_kind).map((k) => ({ value: k, label: LABELS[k] ?? k }));
  const done = { onSuccess: () => { toast.success(tile ? "Tile saved" : "Tile added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.label.trim()) return setError("A tile needs a label.");
    if (f.kind === "crm_record") {
      if (!Object.keys(readers).includes(reader)) return setError("Pick what it counts.");
      if (eventReaders.includes(reader) && !f.ref.split(":")[1]) return setError("Pick the event it counts.");
      if (sourceReaders.includes(reader) && !f.ref.split(":")[1]) return setError("Pick the lead source it counts.");
    }
    const data = { label: f.label, source_kind: f.kind as Kind, source_ref: f.ref.trim() || null, target: f.target.trim() || null, context: f.context.trim() || null, window_days: f.window.trim() ? Number(f.window) : null };
    if (tile) change.mutate({ tileId: tile.id, data }, done);
    else add.mutate({ key: motionKey, data }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={tile ? "Edit tile" : "Add tile"}
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Back</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save tile</Button></>}>
      <div className="flex flex-col gap-3">
        <Field label="Label"><Input value={f.label} onChange={(e) => set("label")(e.target.value)} /></Field>
        <Field label="Where the number comes from"><Choice label="Where the number comes from" value={f.kind} options={options} onChange={changeKind} /></Field>
        {f.kind === "crm_record" ? <Field label="What it counts" hint="Counted from CRM records, read-only. Nothing to type."><Choice label="What it counts" value={reader} none="Pick what it counts" options={Object.entries(readers).map(([value, label]) => ({ value, label }))} onChange={(v) => setF({ ...f, ref: eventReaders.includes(v) || sourceReaders.includes(v) ? `${v}:` : v })} /></Field> : null}
        {f.kind === "crm_record" && eventReaders.includes(reader) ? <Field label="Which event" hint="The event this tile counts."><Choice label="Which event" value={f.ref.split(":")[1] ?? ""} none="Pick an event" options={events.map((e) => ({ value: e.id, label: e.starts ? `${e.name} (${e.starts})` : e.name }))} onChange={(v) => setF({ ...f, ref: `${reader}:${v}` })} /></Field> : null}
        {f.kind === "crm_record" && sourceReaders.includes(reader) ? <Field label="Which lead source" hint="Its Counted by rule decides which leads count; a source with no rule shows no value."><Choice label="Which lead source" value={f.ref.split(":")[1] ?? ""} none="Pick a lead source" options={leadSources.map((s) => ({ value: s.id, label: s.rule ? `${s.name} (${s.rule})` : `${s.name} (no rule yet)` }))} onChange={(v) => setF({ ...f, ref: `${reader}:${v}` })} /></Field> : null}
        {f.kind !== "manual" && f.kind !== "crm_record" ? <Field label="Source detail" hint={REF_HELP[f.kind]}><Input value={f.ref} onChange={(e) => set("ref")(e.target.value)} /></Field> : null}
        <Field label="Target"><Input inputMode="decimal" value={f.target} onChange={(e) => set("target")(e.target.value)} /></Field>
        <Field label="Window in days" hint="For asset metrics and ad spend; 30 when empty."><Input inputMode="numeric" value={f.window} onChange={(e) => set("window")(e.target.value)} /></Field>
        <Field label="Note under the number"><Input value={f.context} onChange={(e) => set("context")(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}

/** Type a number into a manual or metric tile. Its source and the date it is true for are required; the date can't be in the future. */
export function ValueForm({ tile, onClose }: { tile: PlanTileConfig; onClose: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const [f, setF] = useState({ value: "", source: tile.value_source ?? "", asOf: today, note: "" });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const enter = useControlEnterTileValue();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const save = () => {
    if (!f.value.trim() || Number.isNaN(Number(f.value))) return setError("Type the number.");
    if (!f.source.trim()) return setError("Say where the number came from.");
    if (!f.asOf || f.asOf > today) return setError("Pick the date it is true for (not in the future).");
    enter.mutate({ tileId: tile.id, data: { value: f.value.trim(), source: f.source, as_of: `${f.asOf}T00:00:00Z`, note: f.note.trim() || null } }, {
      onSuccess: () => { toast.success("Number saved"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It didn't save. Try again.")),
    });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Enter a number for ${tile.label}`} description="The number, where it came from and the date it is true for. Earlier numbers are kept."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Back</Button><Button variant="primary" loading={enter.isPending} onClick={save}>Save number</Button></>}>
      <div className="flex flex-col gap-3">
        <Field label="Number"><Input inputMode="decimal" value={f.value} onChange={(e) => set("value")(e.target.value)} /></Field>
        <Field label="Source"><Input value={f.source} onChange={(e) => set("source")(e.target.value)} placeholder="GA4, key events report" /></Field>
        <Field label="As of"><Input type="date" max={today} value={f.asOf || dayOf(null)} onChange={(e) => set("asOf")(e.target.value)} /></Field>
        <Field label="Note"><Textarea rows={2} value={f.note} onChange={(e) => set("note")(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
