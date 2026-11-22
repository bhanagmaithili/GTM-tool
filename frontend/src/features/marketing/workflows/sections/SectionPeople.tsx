import { useEffect, useRef, useState } from "react";

import { useWorkflowSaveSetup } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { ChannelTemplate, WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Button, Field, Input, Select, Skeleton, Textarea, toast } from "@/shared/ui";
import { PeopleMultiSelect } from "../detail/PeopleMultiSelect";
import { problem, useChannelTemplate } from "./useChannelTemplate";

type Draft = Pick<ChannelTemplate, "owner_id" | "approver_ids" | "persona" | "motion" | "piece_kind" | "rhythm" | "interval_days" | "theme_request" | "internal_chat_space">;
const pick = (t: ChannelTemplate): Draft => ({ owner_id: t.owner_id ?? null, approver_ids: t.approver_ids ?? [], persona: t.persona ?? null, motion: t.motion ?? null, piece_kind: t.piece_kind, rhythm: t.rhythm, interval_days: t.interval_days ?? null, theme_request: t.theme_request ?? null, internal_chat_space: t.internal_chat_space ?? null });

// The option a saved motion text belongs to, by its M token ("M3 - SI partner leads" is the M3 option); a text that names no sales motion (for example "Be there") shows as Choose a motion.
const motionOf = (text: string | null | undefined, options: { value: string }[]): string => {
  const token = /(?<![A-Za-z0-9])M([1-5])(?![A-Za-z0-9])/i.exec(text ?? "")?.[1];
  return token ? (options.find((o) => o.value.toUpperCase().startsWith(`M${token}`))?.value ?? "") : "";
};

/** People and what each new piece of the channel starts with: author (owner), researcher, up to two approvers, persona, motion text, piece kind, rhythm and the theme request wording. Saves with the rest of the template. Starts nothing. */
export type PeoplePatch = { template?: Partial<ChannelTemplate>; researcher?: string | null };

export function SectionPeople({ data, readOnly, showAuthor = true, onPatch, resetKey }: { data: WorkflowChannelDetail; readOnly: boolean; showAuthor?: boolean; onPatch?: (patch: PeoplePatch | null) => void; resetKey?: number }) {
  const { view, query, save, saving } = useChannelTemplate(data.channel.id);
  const saveSetup = useWorkflowSaveSetup();
  const savedResearcher = ((data.sections.find((s) => s.name === "People")?.values ?? {}) as Record<string, unknown>).researcher as string | undefined;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [researcher, setResearcher] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const patchRef = useRef(onPatch);
  patchRef.current = onPatch;
  useEffect(() => { setDraft(null); setResearcher(null); }, [view, resetKey]); // a new answer from the server, or the page's Cancel, drops the local draft
  // With onPatch the page saves everything with its one Save setup: this section only reports what is pending (null when nothing is).
  useEffect(() => { patchRef.current?.(draft === null && researcher === null ? null : { ...(draft ? { template: { ...draft, interval_days: draft.rhythm === "custom" ? draft.interval_days : null } } : {}), ...(researcher !== null ? { researcher: researcher || null } : {}) }); }, [draft, researcher]);
  if (query.isPending) return <Skeleton className="h-48 w-full" />;
  if (query.isError || !view) return <p role="alert" className="text-sm text-danger">{problem(query.error)}</p>;
  const locked = readOnly || !view.editable;
  const d = { ...(draft ?? pick(view.template)), approver_ids: (draft ?? pick(view.template)).approver_ids ?? [] };
  const set = (patch: Partial<Draft>) => setDraft({ ...d, ...patch });
  const who = researcher ?? savedResearcher ?? "";
  const people = data.people.map((p) => ({ value: p.id, label: p.name }));
  const onSave = () => {
    setError(null);
    const done = () => toast.success("Saved. Nothing was started.");
    const template = () => save({ ...d, interval_days: d.rhythm === "custom" ? d.interval_days : null }, { onSuccess: done, onError: setError });
    if (researcher !== null && researcher !== (savedResearcher ?? "")) saveSetup.mutate({ channelId: data.channel.id, data: { sections: { People: { researcher: researcher || null } } } }, { onSuccess: template, onError: (e) => setError(problem(e)) });
    else template();
  };
  return (
    <section className="flex flex-col gap-3" aria-label="People">
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      {showAuthor ? (
      <Field label="Author (owner)" hint="Writes the pieces for this channel; the channel's owner when left empty.">
        <Select aria-label="Author" className="max-w-sm" value={d.owner_id ?? ""} disabled={locked} onChange={(e) => set({ owner_id: e.target.value || null })}><option value="">The channel's owner</option>{people.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</Select>
      </Field>
      ) : null}
      <Field label="Researcher" hint="Reviews research. Needed only when a research step is used.">
        <Select aria-label="Researcher" className="max-w-sm" value={who} disabled={locked} onChange={(e) => setResearcher(e.target.value)}><option value="">Not set</option>{people.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</Select>
      </Field>
      <Field label="Approvers" hint="Up to two. The first approves, the second approves after.">
        {locked ? <p className="text-sm">{d.approver_ids.map((id) => people.find((p) => p.value === id)?.label).filter(Boolean).join(", ") || "The channel's approver"}</p>
          : <PeopleMultiSelect label="Approvers" people={data.people} value={d.approver_ids} onChange={(ids) => set({ approver_ids: ids.slice(-2) })} />}
      </Field>
      {view.allow_agent !== false ? <Field label="Internal chat space (name only)" hint="Where an internal-chat message is shared, for a channel that packages for internal chat (Employee share kit). No default: type it. Needed before that channel can be approved."><Input aria-label="Internal chat space (name only)" maxLength={120} value={d.internal_chat_space ?? ""} disabled={locked} onChange={(e) => set({ internal_chat_space: e.target.value || null })} /></Field> : null}
      <Field label="Persona" hint="Who the content is for, in words. Goes to the Brief agent."><Input aria-label="Persona" maxLength={300} value={d.persona ?? ""} disabled={locked} onChange={(e) => set({ persona: e.target.value || null })} /></Field>
      <div className="flex flex-col">
      <Field label="Motion" hint="The sales motion this channel's content is for (M1 to M5). The Brief agent reads it. Separate from Motions it feeds on Identity.">
        <Select aria-label="Motion" value={motionOf(d.motion, view.options.motions ?? [])} disabled={locked} onChange={(e) => set({ motion: e.target.value || null })}>
          <option value="">Choose a motion</option>{(view.options.motions ?? []).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </Select>
      </Field>
      {view.motion_defaulted && draft === null ? <p className="mt-1 text-xs text-fg-muted" data-testid="motion-default-note">Default, saved on the next Save.</p> : null}
      </div>
      <div className="flex flex-wrap gap-3">
        <Field label="Piece kind"><Select aria-label="Piece kind" value={d.piece_kind} disabled={locked} onChange={(e) => set({ piece_kind: e.target.value as Draft["piece_kind"] })}>{view.options.piece_kinds.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</Select></Field>
        <Field label="Rhythm"><Select aria-label="Rhythm" value={d.rhythm} disabled={locked} onChange={(e) => set({ rhythm: e.target.value as Draft["rhythm"] })}>{view.options.rhythms.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</Select></Field>
        {d.rhythm === "custom" ? <Field label="Days between periods"><Input aria-label="Days between periods" type="number" min={1} max={366} className="w-24" value={d.interval_days ?? ""} disabled={locked} onChange={(e) => set({ interval_days: Number(e.target.value) || null })} /></Field> : null}
      </div>
      <Field label="What the theme request asks for" hint="The first task's wording. Empty uses the standard wording."><Textarea aria-label="Theme request" rows={3} maxLength={2000} value={d.theme_request ?? ""} disabled={locked} onChange={(e) => set({ theme_request: e.target.value || null })} /></Field>
      {locked ? <p className="text-xs text-fg-muted">{view.editable ? "Only marketing admins change this." : "Phase 2/3: shown read-only."}</p> : onPatch ? null : (
        <div className="flex flex-col gap-1"><p className="text-xs text-fg-muted">Save people saves this section only: the people, persona, motion, piece kind, rhythm and theme wording.</p><Button variant="primary" size="sm" className="self-start" disabled={draft === null && researcher === null} loading={saving || saveSetup.isPending} onClick={onSave}>Save people</Button></div>
      )}
    </section>
  );
}
