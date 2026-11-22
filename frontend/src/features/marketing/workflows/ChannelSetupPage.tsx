import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import { getWorkflowChannelQueryKey, getWorkflowChannelsQueryKey, useWorkflowChannel, useWorkflowNewFlow, useWorkflowSaveSetup } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import { useListMarketingConnections } from "@/shared/api/generated/marketing-connections/marketing-connections";
import type { WorkflowChannelDetail, WorkflowSection, WorkflowStep } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Field, Page, Select, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { When } from "./detail/When";
import { ChannelGoalsCard } from "../goals/ChannelGoalsCard";
import { NotActiveTag } from "./NotActiveTag";
import { FieldInput, shown, visible, type Values } from "./FieldInput";
import { agentActions, sectionApplies } from "./visibility";
import { DerivedChecker } from "./detail/DerivedChecker";
import { TemplateFields } from "./sections/TemplateFields";
import { TrackingSection, preflightOf } from "./sections/TrackingSection";
import { connectionWarnings } from "./detail/connectionWarnings";
import { DetailShell } from "./detail/DetailShell";
import { PersonSelect } from "./detail/PersonSelect";
import { SectionFrame } from "./detail/SectionFrame";
import type { DetailSection } from "./detail/sections";
import { SummarySection } from "./detail/SummarySection";
import { mergePatch, type TemplatePatch } from "./detail/templatePatch";
import { ApproveSetupButton } from "./sections/ApproveSetupButton";
import { SectionApproval } from "./sections/SectionApproval";
import { SectionPeople } from "./sections/SectionPeople";
import { useChannelTemplate } from "./sections/useChannelTemplate";
import { StepsBlock } from "./detail/StepsBlock";
import { StepsPreflight } from "./detail/StepsPreflight";
import { LoadFailed } from "../NoAccess";

const problem = (e: unknown) => (isApiError(e) ? e.message : "It didn't save. Try again.");

function SectionForm({ section, values, onChange, people, readOnly, warnings = [], extra }: { section: WorkflowSection; values: Values; onChange: (key: string, v: unknown) => void; people: WorkflowChannelDetail["people"]; readOnly: boolean; warnings?: string[]; extra?: ReactNode }) {
  return (
    <SectionFrame title={section.name} note={section.note && readOnly ? section.note : undefined} muted={readOnly}>
      {(section.fields ?? []).filter((f) => visible(f, values)).map((f) => (
        <div key={f.key} className="flex flex-col items-start gap-1">
          <Field label={f.label} hint={f.note || undefined} className="w-full">
            <FieldInput field={f} value={shown(f, values)} onChange={(v) => onChange(f.key, v)} people={people} readOnly={readOnly} siblings={values} />
          </Field>
          {f.inactive ? <NotActiveTag /> : null}
        </div>
      ))}
      {extra}
      {warnings.map((w) => <p key={w} role="status" className="rounded-md border border-warning/40 bg-warning/10 p-2 text-xs text-fg">{w}</p>)}
    </SectionFrame>
  );
}

/** One channel's setup: Back, then who owns it, its status and the sections of its type. The three piece-based types are editable; the others read-only until their module is built. Nothing is sent or posted. */
export function ChannelSetupPage() {
  const { channelId } = useParams();
  const [params, setParams] = useSearchParams();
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
  const [peoplePatch, setPeoplePatch] = useState<TemplatePatch | null>(null);
  const [stepsPatch, setStepsPatch] = useState<TemplatePatch | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const template = useChannelTemplate(channelId ?? "");
  const connections = useListMarketingConnections({ query: { retry: false } }); // for the "not connected yet" warnings; an error just hides them
  const [fieldPatches, setFieldPatches] = useState<Record<string, TemplatePatch | null>>({});
  const onFields = (key: string) => (p: TemplatePatch | null) => setFieldPatches((all) => ({ ...all, [key]: p }));
  const patch = [peoplePatch, stepsPatch, ...Object.values(fieldPatches)].reduce(mergePatch, null);
  const [category, setCategory] = useState<string | null>(null);
  const [motions, setMotions] = useState<string[] | null>(null);
  const [steps, setSteps] = useState<WorkflowStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = query.data;
  useEffect(() => {
    if (data) { setOwner(data.channel.owner?.id ?? ""); setStatus(data.channel.status); setReason(data.channel.status_reason ?? ""); setEdited({}); setSteps(null); setCategory(null); setMotions(null); setPeoplePatch(null); setStepsPatch(null); setFieldPatches({}); setResetKey((k) => k + 1); }
  }, [data]);
  const cancel = () => { if (data) { setOwner(data.channel.owner?.id ?? ""); setStatus(data.channel.status); setReason(data.channel.status_reason ?? ""); setEdited({}); setSteps(null); setCategory(null); setMotions(null); setPeoplePatch(null); setStepsPatch(null); setResetKey((k) => k + 1); setError(null); } };
  const merged = (s: WorkflowSection): Values => ({ ...(s.values as Values), ...(edited[s.name] ?? {}) });
  const refresh = () => { void queryClient.invalidateQueries({ queryKey: getWorkflowChannelQueryKey(channelId) }); void queryClient.invalidateQueries({ queryKey: getWorkflowChannelsQueryKey() }); };
  const dirty = useMemo(() => Object.keys(edited).length > 0 || patch !== null || steps !== null || category !== null || motions !== null || owner !== (data?.channel.owner?.id ?? "") || status !== (data?.channel.status ?? ""), [edited, patch, steps, category, motions, owner, status, data]);
  if (query.isPending) return <Page><Skeleton className="m-6 h-64" /></Page>;
  if (query.isError || !data) return <Page><LoadFailed error={query.error} title="This channel could not load" /></Page>;
  const ch = data.channel;
  const readOnly = !ch.editable;
  const onSave = () => {
    setError(null);
    const researcherChanged = patch !== null && "researcher" in patch;
    const body = {
      ...(owner && owner !== (ch.owner?.id ?? "") ? { owner_user_id: owner } : {}), ...(status !== ch.status ? { status: status, status_reason: reason || undefined } : {}),
      sections: researcherChanged ? { ...edited, People: { ...(edited.People ?? {}), researcher: patch.researcher ?? null } } : edited,
      ...(category !== null || motions !== null ? { identity: {
        ...(category !== null ? { category: category === data.identity.category_default ? "" : category } : {}),
        ...(motions !== null ? { motions: [...motions].sort().join("|") === [...data.identity.motions_default].sort().join("|") ? [] : motions } : {}),
      } } : {}),
      ...(steps !== null ? { steps: steps as unknown as Record<string, unknown>[] } : {}),
    };
    const pageChanged = Object.keys(body.sections).length > 0 || Object.keys(body).length > 1;
    const done = () => { toast.success("Setup saved. Nothing was sent or posted."); setPeoplePatch(null); setStepsPatch(null); setResetKey((k) => k + 1); refresh(); };
    // One Save: the page's own fields first, then the template (steps, people, persona...) in the same click.
    const saveTemplate = () => (patch?.template ? template.save(patch.template, { onSuccess: done, onError: setError }) : done());
    if (pageChanged) save.mutate({ channelId: ch.id, data: body }, { onSuccess: saveTemplate, onError: (e) => setError(problem(e)) });
    else saveTemplate();
  };
  const toggleFlow = (on: boolean) => flow.mutate({ channelId: ch.id, data: { on } }, { onSuccess: () => { toast.success(on ? "New flow switched on for this channel" : "New flow switched off"); refresh(); }, onError: (e) => toast.error(problem(e)) });
  const actions = agentActions(patch?.template?.steps ?? template.view?.template?.steps);
  const quiet = new Set(["Identity", "Result goals", "Workflow steps", "People"]);
  const onField = (name: string) => (k: string, v: unknown) => setEdited((e) => ({ ...e, [name]: { ...(e[name] ?? {}), [k]: v } }));
  const identity = data.sections.find((s) => s.name === "Identity");
  const people = data.sections.find((s) => s.name === "People");
  // The author, researcher and approvers are CP1's own section (saved with the template); the rest of the People fields (backup, escalation) come from the type's People section.
  const peopleRest = people ? { ...people, fields: (people.fields ?? []).filter((f) => f.key !== "researcher" && f.key !== "approvers") } : null;
  const rail: DetailSection[] = [
    { id: "Summary", label: "Summary", node: <SummarySection data={data} onOpen={(id) => setParams({ open: id }, { replace: true })} /> },
    {
      id: "Identity", label: "Identity",
      node: (
        <SectionFrame title="Identity" muted={readOnly}>
          <Field label="Channel name" hint="It comes from the channel list and cannot be renamed here."><span className="text-sm font-medium break-words">{ch.name}</span></Field>
          <Field label="Category" hint={data.identity.category_default ? `Default for this channel: ${data.identity.category_default}.` : undefined}>
            <Select aria-label="Category" value={category ?? data.identity.category ?? ""} disabled={readOnly} onChange={(e) => setCategory(e.target.value)}>
              {data.identity.category ? null : <option value="">No category</option>}
              {data.identity.category_options.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </Field>
          <Field label="Channel type" hint="Decides the unit of work and which sections this page shows."><span className="text-sm">{ch.type_label ?? "—"}</span></Field>
          <TemplateFields channelId={ch.id} which={["motion"]} readOnly={readOnly} onPatch={onFields("motion")} resetKey={resetKey} />
          {(identity?.fields ?? []).filter((f) => visible(f, merged(identity!))).map((f) => (
            <Field key={f.key} label={f.label} hint={f.note || undefined}><FieldInput field={f} value={shown(f, merged(identity!))} onChange={(v) => onField("Identity")(f.key, v)} people={data.people} readOnly={readOnly || !identity!.editable} /></Field>
          ))}
        </SectionFrame>
      ),
    },
    ...data.sections.filter((s) => !quiet.has(s.name) && sectionApplies(s, actions)).map((s) => ({
      id: s.name, label: s.name,
      node: s.name === "Audit" || s.name === "AI-answers tracking" ? <TrackingSection section={s} values={merged(s)} readOnly={readOnly || !s.editable} people={data.people} onChange={onField(s.name)} preflight={preflightOf(data, s.name)} /> : <SectionForm section={s} values={merged(s)} readOnly={readOnly || !s.editable} people={data.people} onChange={onField(s.name)} warnings={connectionWarnings(s.name, merged(s), connections.data?.items)} extra={s.name === "Content template" ? <DerivedChecker steps={patch?.template?.steps ?? template.view?.template?.steps} /> : s.name === "Destination and publishing" && merged(s).destination === "Internal chat space" ? <TemplateFields channelId={ch.id} which={["internal_chat_space"]} readOnly={readOnly || !s.editable} onPatch={onFields("space")} resetKey={resetKey} /> : null} />,
    })),
    ...(data.sections.some((s) => s.name === "Result goals") ? [{ id: "Result goals", label: "Result goals", node: <SectionFrame title="Goals" muted={readOnly}><ChannelGoalsCard channelId={ch.id} people={data.people} /></SectionFrame> }] : []),
    {
      id: "People and approval", label: "People and approval",
      node: (
        <div className="flex flex-col gap-3">
          <SectionFrame title="People and approval" muted={readOnly}>
            <Field label="Owner or author" hint="Owns the channel and writes its pieces. Shown in the channel list."><PersonSelect label="Owner or author" people={data.people} value={owner} readOnly={readOnly} onChange={setOwner} /></Field>
            <SectionPeople data={data} readOnly={readOnly} showAuthor={false} onPatch={setPeoplePatch} resetKey={resetKey} />
          </SectionFrame>
          {peopleRest && (peopleRest.fields ?? []).length ? <SectionForm section={{ ...peopleRest, name: "Backup and escalation" }} values={merged(people!)} readOnly={readOnly || !people!.editable} people={data.people} onChange={onField("People")} /> : null}
          <SectionApproval data={data} readOnly={readOnly} />
        </div>
      ),
    },
    ...(data.sections.some((s) => s.name === "Workflow steps") ? [{ id: "Workflow steps", label: "Workflow steps", node: <SectionFrame title="Workflow steps" note={data.steps_note} muted={readOnly}><StepsBlock data={data} readOnly={readOnly} steps={steps} onSteps={setSteps} people={data.people} onPatch={setStepsPatch} resetKey={resetKey} /><StepsPreflight channelId={ch.id} /></SectionFrame> }] : []),
    {
      id: "New flow", label: "New flow",
      node: (
        <SectionFrame title="New flow" note="Off by default. It only marks this channel for the new content flow; the old screens work as before and nothing is scheduled or sent.">
          <div className="flex items-center justify-between gap-3">
            {isCeo ? <span className="text-sm text-fg-muted">Only the CEO switches a channel on.</span> : <span className="text-xs font-medium text-fg-muted">Switching a channel on is done by the CEO after sign-off</span>}
            <Switch label="New flow for this channel" checked={ch.new_flow} disabled={readOnly || !isCeo || flow.isPending} onChange={toggleFlow} />
          </div>
        </SectionFrame>
      ),
    },
    {
      id: "Advanced", label: "Advanced",
      node: (
        <SectionFrame title="Advanced" note="Rarely changed." muted={readOnly}>
          <Field label="Status" hint="Paused stops new slots; work already open continues.">
            <Select aria-label="Status" value={status} disabled={readOnly} onChange={(e) => setStatus(e.target.value)}>{data.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</Select>
          </Field>
          {status === "parked" && !readOnly ? <Field label="Why it is parked"><input aria-label="Why it is parked" className="h-8 w-full rounded-md border border-line bg-surface px-2 text-sm" value={reason} onChange={(e) => setReason(e.target.value)} /></Field> : null}
        </SectionFrame>
      ),
    },
  ];
  return (
    <DetailShell
      header={<>
        <h1 className="text-lg font-semibold tracking-tight break-words">{ch.name}</h1>
        <p className="text-sm text-fg-muted">{ch.category ?? "No category"} · {ch.type_label ?? "No type"} · feeds {ch.feeds.join(", ") || "no motion"}</p>
        <div className="mt-1 flex flex-wrap items-center gap-2"><Tag color={ch.status === "active" ? "green" : "gray"}>{ch.status_label}</Tag><Tag color={ch.new_flow ? "green" : "gray"}>{ch.new_flow ? "New flow on" : "New flow off"}</Tag></div>
      </>}
      actions={<>{readOnly ? <Tag color="gray">Phase 2/3: read-only</Tag> : null}<ApproveSetupButton data={data} /></>}
      footer={readOnly ? undefined : <>
        <p className="min-w-0 text-xs text-fg-muted">Changes apply to slots created after you save.{data.last_changed_at ? <> Last changed by {data.last_changed_by?.name ?? "someone"}, <When value={data.last_changed_at} />.</> : null}{dirty ? " You have unsaved changes." : ""}</p>
        <div className="flex gap-2"><Button variant="secondary" disabled={!dirty} onClick={cancel}>Cancel</Button><Button variant="primary" disabled={!dirty} loading={save.isPending || template.saving} onClick={onSave}>Save setup</Button></div>
      </>}
      banner={<>
        {ch.fit ? <p className="rounded-md border border-line-subtle bg-surface p-2 text-sm text-fg-muted">{ch.fit}</p> : null}
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
        {ch.editable && data.missing_required.length ? <p className="text-xs text-fg-muted">Still to fill in before it can be Active: {data.missing_required.join("; ")}.</p> : null}
      </>}
      sections={rail}
      initial={params.get("open") ?? undefined}
    />
  );
}

export default ChannelSetupPage;
