import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { getWorkflowChannelQueryKey, getWorkflowChannelsQueryKey, useWorkflowChannel, useWorkflowNewFlow, useWorkflowSaveSetup } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { WorkflowChannelDetail, WorkflowSection, WorkflowStep } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Field, Page, PageHeader, Select, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { ChannelGoalsCard } from "../goals/ChannelGoalsCard";
import { FieldInput, shown, visible, type Values } from "./FieldInput";
import { StepsEditor } from "./StepsEditor";
import { LoadFailed } from "../NoAccess";

const problem = (e: unknown) => (isApiError(e) ? e.message : "It didn't save. Try again.");

function SectionForm({ section, values, onChange, people, readOnly }: { section: WorkflowSection; values: Values; onChange: (key: string, v: unknown) => void; people: WorkflowChannelDetail["people"]; readOnly: boolean }) {
  return (
    <section className="flex flex-col gap-3 rounded-md border border-line-subtle p-3" aria-label={section.name}>
      <h2 className="text-sm font-semibold">{section.name}</h2>
      {section.note && readOnly ? <p className="text-xs text-fg-muted">{section.note}</p> : null}
      {(section.fields ?? []).filter((f) => visible(f, values)).map((f) => (
        <Field key={f.key} label={f.label} hint={f.note || undefined}>
          <FieldInput field={f} value={shown(f, values)} onChange={(v) => onChange(f.key, v)} people={people} readOnly={readOnly} />
        </Field>
      ))}
    </section>
  );
}

/** One channel's setup: Back, then who owns it, its status and the sections of its type. The three piece-based types are editable; the others read-only until their module is built. Nothing is sent or posted. */
export function ChannelSetupPage() {
  const { channelId } = useParams();
  const query = useWorkflowChannel(channelId ?? "", { query: { enabled: Boolean(channelId) } });
  const queryClient = useQueryClient();
  const save = useWorkflowSaveSetup();
  const flow = useWorkflowNewFlow();
  const { data: me } = useMe();
  const isCeo = me?.role === "ceo";
  const [owner, setOwner] = useState("");
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const [edited, setEdited] = useState<Record<string, Values>>({});
  const [steps, setSteps] = useState<WorkflowStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = query.data;
  useEffect(() => {
    if (data) { setOwner(data.channel.owner?.id ?? ""); setStatus(data.channel.status); setReason(data.channel.status_reason ?? ""); setEdited({}); setSteps(null); }
  }, [data]);
  const merged = (s: WorkflowSection): Values => ({ ...(s.values as Values), ...(edited[s.name] ?? {}) });
  const refresh = () => { void queryClient.invalidateQueries({ queryKey: getWorkflowChannelQueryKey(channelId) }); void queryClient.invalidateQueries({ queryKey: getWorkflowChannelsQueryKey() }); };
  const dirty = useMemo(() => Object.keys(edited).length > 0 || steps !== null || owner !== (data?.channel.owner?.id ?? "") || status !== (data?.channel.status ?? ""), [edited, steps, owner, status, data]);
  if (query.isPending) return <Page><Skeleton className="m-6 h-64" /></Page>;
  if (query.isError || !data) return <Page><LoadFailed error={query.error} title="This channel could not load" /></Page>;
  const ch = data.channel;
  const readOnly = !ch.editable;
  const onSave = () => {
    setError(null);
    const body = {
      ...(owner && owner !== (ch.owner?.id ?? "") ? { owner_user_id: owner } : {}), ...(status !== ch.status ? { status: status, status_reason: reason || undefined } : {}),
      sections: edited, ...(steps !== null ? { steps: steps as unknown as Record<string, unknown>[] } : {}),
    };
    save.mutate({ channelId: ch.id, data: body }, { onSuccess: () => { toast.success("Setup saved. Nothing was sent or posted."); refresh(); }, onError: (e) => setError(problem(e)) });
  };
  const toggleFlow = (on: boolean) => flow.mutate({ channelId: ch.id, data: { on } }, { onSuccess: () => { toast.success(on ? "New flow switched on for this channel" : "New flow switched off"); refresh(); }, onError: (e) => toast.error(problem(e)) });
  return (
    <Page>
      <PageHeader title={ch.name} eyebrow={<Link to="/marketing/workflows" className="inline-flex items-center gap-1 font-medium text-accent hover:underline"><ArrowLeft className="size-3.5" /> Back to Channels</Link>}
        description={`${ch.category ?? "No category"} · ${ch.type_label ?? "No type"} · feeds ${ch.feeds.join(", ") || "no motion"}`}
        actions={readOnly ? <Tag color="gray">Phase 2/3: read-only</Tag> : <Button variant="primary" disabled={!dirty} loading={save.isPending} onClick={onSave}>Save setup</Button>} />
      <div className="flex max-w-4xl flex-col gap-4 p-4 md:p-6">
        {ch.fit ? <p className="rounded-md bg-surface-overlay p-2 text-sm text-fg-muted">{ch.fit}</p> : null}
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
        <section className="flex flex-col gap-3 rounded-md border border-line-subtle p-3" aria-label="Identity">
          <h2 className="text-sm font-semibold">Identity</h2>
          <Field label="Channel name" hint="It comes from the channel list and cannot be renamed here."><span className="text-sm font-medium">{ch.name}</span></Field>
          <Field label="Category"><span className="text-sm">{ch.category ?? "—"}</span></Field>
          <Field label="Channel type" hint="Decides the unit of work and which sections this page shows."><span className="text-sm">{ch.type_label ?? "—"}</span></Field>
          <Field label="Motions it feeds"><span className="text-sm">{ch.feeds.join(", ") || "—"}</span></Field>
          <Field label="Owner or author">
            <Select aria-label="Owner or author" value={owner} disabled={readOnly} onChange={(e) => setOwner(e.target.value)}><option value="">Not chosen</option>{data.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
          </Field>
          <Field label="Status" hint="Paused stops new slots; work already open continues.">
            <Select aria-label="Status" value={status} disabled={readOnly} onChange={(e) => setStatus(e.target.value)}>{data.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</Select>
          </Field>
          {status === "parked" && !readOnly ? <Field label="Why it is parked"><input aria-label="Why it is parked" className="h-8 w-full rounded-md border border-line bg-surface px-2 text-sm" value={reason} onChange={(e) => setReason(e.target.value)} /></Field> : null}
          {ch.editable && data.missing_required.length ? <p className="text-xs text-fg-muted">Still to fill in before it can be Active: {data.missing_required.join("; ")}.</p> : null}
        </section>
        {data.sections.filter((s) => s.name !== "Identity" && s.name !== "Result goals" && s.name !== "Workflow steps").map((s) => (
          <SectionForm key={s.name} section={s} values={merged(s)} readOnly={readOnly || !s.editable} people={data.people}
            onChange={(k, v) => setEdited((e) => ({ ...e, [s.name]: { ...(e[s.name] ?? {}), [k]: v } }))} />
        ))}
        {data.sections.some((s) => s.name === "Result goals") ? (
          <section className="rounded-md border border-line-subtle" aria-label="Goals"><h2 className="px-4 pt-3 text-sm font-semibold">Goals</h2><ChannelGoalsCard channelId={ch.id} people={data.people} /></section>
        ) : null}
        {data.sections.some((s) => s.name === "Workflow steps") ? (
          <section className="flex flex-col gap-2 rounded-md border border-line-subtle p-3" aria-label="Workflow steps">
            <h2 className="text-sm font-semibold">Workflow steps</h2>
            <p className="text-xs text-fg-muted">{data.steps_note}{data.steps_are_default ? " These are the default steps for this type." : ""}</p>
            <StepsEditor steps={steps ?? data.steps} onChange={setSteps} people={data.people} readOnly={readOnly} />
          </section>
        ) : null}
        <section className="flex items-center justify-between gap-3 rounded-md border border-line-subtle p-3" aria-label="New flow">
          <div><h2 className="text-sm font-semibold">New flow</h2><p className="text-xs text-fg-muted">Off by default. It only marks this channel for the new content flow; the old screens work as before and nothing is scheduled or sent.</p>{isCeo ? null : <p className="text-xs font-medium text-fg-muted">Switching a channel on is done by the CEO after sign-off</p>}</div>
          <Switch label="New flow for this channel" checked={ch.new_flow} disabled={readOnly || !isCeo || flow.isPending} onChange={toggleFlow} />
        </section>
      </div>
    </Page>
  );
}

export default ChannelSetupPage;
