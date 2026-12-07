import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Card, Field, Input, Select, Skeleton, Tag, toast } from "@/shared/ui";
import { type MappingBody, useMapping, useResetMapping, useSaveMapping } from "./sendsApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");
const SHOWN = ["discovery_done", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "closed_won"];

/** Send to platforms > Event mapping: what an MQL and an SQL event is worth, which deal stage makes which event, and how old an event may be when it is sent to each platform. A marketing admin edits it; it changes the rows built from now on. */
export function EventMapping() {
  const found = useMapping();
  const save = useSaveMapping();
  const reset = useResetMapping();
  const [draft, setDraft] = useState<MappingBody | null>(null);
  const data = found.data;
  if (!data) return <Skeleton className="h-48" />;
  const now: MappingBody = draft ?? { values: data.values, deal_stage: data.deal_stage, windows: data.windows };
  const edit = data.can_edit;
  const set = (more: Partial<MappingBody>) => setDraft({ ...now, ...more });
  const done = (message: string) => ({ onSuccess: () => { setDraft(null); toast.success(message); }, onError: (e: unknown) => toast.error(why(e)) });
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-fg-muted">This is what is built into each morning's batch. A change applies to events built from now on; events already built keep their value, and nothing is sent by saving.{data.saved_by ? ` Last saved by ${data.saved_by}.` : ""}</p>
      <Card className="flex flex-col gap-3 p-4">
        <h3 className="text-sm font-semibold">What each event is worth</h3>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="MQL event (USD): sent when the score rule is met or a person pushes to sales. Change the rule in Lead scoring."><Input type="number" disabled={!edit} value={now.values.mql} onChange={(e) => set({ values: { ...now.values, mql: e.target.value } })} /></Field>
          <Field label="SQL event (USD)"><Input type="number" disabled={!edit} value={now.values.sql} onChange={(e) => set({ values: { ...now.values, sql: e.target.value } })} /></Field>
        </div>
        <p className="text-xs text-fg-muted">Opportunity sends the deal amount and Closed won sends the revenue: they are the deal's own.</p>
      </Card>
      <Card className="flex flex-col gap-3 p-4">
        <h3 className="text-sm font-semibold">Which deal stage makes which event</h3>
        <div className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {data.stages.filter((s) => SHOWN.includes(s.id)).map((s) => (
            <Field key={s.id} label={s.label}>
              <Select disabled={!edit} value={now.deal_stage[s.id] ?? ""} onChange={(e) => { const next = { ...now.deal_stage }; if (e.target.value) next[s.id] = e.target.value; else delete next[s.id]; set({ deal_stage: next }); }}>
                <option value="">No event</option>
                {Object.entries(data.events).filter(([k]) => k !== "mql").map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </Select>
            </Field>
          ))}
        </div>
        <p className="text-xs text-fg-muted">The first time a deal reaches a stage that makes an event, that event is built, once per person and platform.</p>
      </Card>
      <Card className="flex flex-col gap-3 p-4">
        <h3 className="text-sm font-semibold">How old an event may be when it is sent (days)</h3>
        <div className="grid gap-3 sm:grid-cols-3">
          {Object.entries(data.platforms).map(([key, label]) => (
            <Field key={key} label={label}><Input type="number" disabled={!edit} value={String(now.windows[key])} onChange={(e) => set({ windows: { ...now.windows, [key]: Number(e.target.value) } })} /></Field>
          ))}
        </div>
        <p className="text-xs text-fg-muted">Older than this, an event is skipped as "expired for this platform" and stays in the CRM. Confirm each limit with the platform.</p>
      </Card>
      {edit ? (
        <div className="flex items-center gap-2">
          <Button disabled={!draft} loading={save.isPending} onClick={() => draft && save.mutate({ values: draft.values, deal_stage: draft.deal_stage, windows: draft.windows }, done("Event mapping saved."))}>Save</Button>
          <Button variant="secondary" disabled={!data.changed && !draft} loading={reset.isPending} onClick={() => reset.mutate(undefined, done("Back to the Demand gen flow's values."))}>Back to the starting values</Button>
          {data.changed ? <Tag color="blue">Changed from the starting values</Tag> : null}
        </div>
      ) : <p className="text-xs text-fg-muted">Only a marketing admin changes the mapping.</p>}
    </div>
  );
}
