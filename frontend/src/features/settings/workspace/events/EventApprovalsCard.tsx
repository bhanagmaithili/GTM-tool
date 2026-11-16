import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, BadgeCheck, X } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetEventConfigQueryKey, saveEventConfig, useGetEventConfig } from "@/shared/api/generated/events/events";
import type { ApprovalStepIn, EventConfig } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, ErrorState, MultiSelect, Segmented, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

type Mode = "sequence" | "all";
interface Draft {
  chain: Record<string, ApprovalStepIn[]>;
  mode: Record<string, Mode>;
  cc: string[];
}

const KINDS: [string, string][] = [["qualification", "Qualification"], ["commercial", "Commercial"], ["finance", "Finance"], ["expense", "Small requests (booth, shipping, gifts, travel)"]];
const ROLES: [string, string][] = [["admin", "Admins"], ["marketing_head", "Head of marketing"], ["sales_head", "Head of sales"], ["marketing", "Marketing"], ["finance", "Finance"]];

const draftOf = (config: EventConfig): Draft => ({ chain: { ...(config.approval_chain ?? {}) }, mode: { ...(config.approval_mode ?? {}) }, cc: [...(config.approval_email_cc ?? [])] });
const stepKey = (step: ApprovalStepIn) => (step.user_id ? `u:${step.user_id}` : `r:${step.role}`);

/**
 * Admins only: the event approval settings that were API-only until now. The email switch ships OFF and asks before it is turned
 * on; who is copied, how each kind of request is answered (in order, or all of them in any order) and who answers it are saved
 * together. Saving never sends anything.
 */
export function EventApprovalsCard() {
  const queryClient = useQueryClient();
  const query = useGetEventConfig();
  const { data: team } = useListTeamMembers();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmingReplies, setConfirmingReplies] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (query.data) setDraft((current) => current ?? draftOf(query.data));
  }, [query.data]);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Event approvals didn't load" />;
  const config = query.data;
  const names = new Map((team ?? []).map((person) => [person.id, person.name]));
  const nameOf = (step: ApprovalStepIn) => (step.user_id ? (names.get(step.user_id) ?? "A teammate") : (ROLES.find(([role]) => role === step.role)?.[1] ?? step.role ?? ""));
  const clean = (chain: Record<string, ApprovalStepIn[]>) => Object.fromEntries(Object.entries(chain).map(([kind, steps]) => [kind, steps.map((step) => (step.user_id ? { user_id: step.user_id } : { role: step.role }))]));
  const persist = async (change: Parameters<typeof saveEventConfig>[0], then: (next: EventConfig) => void) => {
    setBusy(true);
    try {
      const next = await saveEventConfig(change);
      queryClient.setQueryData(getGetEventConfigQueryKey(), next);
      then(next);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    } finally {
      setBusy(false);
    }
  };
  const saved = draftOf(config);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const steps = (kind: string) => draft.chain[kind] ?? [];
  const setSteps = (kind: string, next: ApprovalStepIn[]) => setDraft({ ...draft, chain: { ...draft.chain, [kind]: next } });
  const move = (kind: string, index: number, by: number) => {
    const next = [...steps(kind)];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    setSteps(kind, next);
  };
  const add = (kind: string, value: string) => {
    if (!value) return;
    const step: ApprovalStepIn = value.startsWith("u:") ? { user_id: value.slice(2) } : { role: value.slice(2) as ApprovalStepIn["role"] };
    if (!steps(kind).some((existing) => stepKey(existing) === value)) setSteps(kind, [...steps(kind), step]);
  };
  const emailOn = config.approval_email_enabled ?? false;
  const repliesOn = config.approval_email_reply_capture_enabled ?? false;
  return (
    <>
      <SettingsCard
        title="Event approvals"
        icon={<BadgeCheck aria-hidden className="size-4 text-fg-muted" />}
        description="Who answers each kind of event approval request, and whether approvers are emailed about one. Saving here never sends anything."
        save={{ dirty, saving: busy, onSave: () => void persist({ approval_chain: clean(draft.chain), approval_mode: draft.mode, approval_email_cc: draft.cc }, (next) => setDraft(draftOf(next))), onDiscard: () => setDraft(saved) }}
      >
        <SettingRow label="Email approvers about a request" description={emailOn ? "On: approvers get an email with a link to the request. Approving is always done in the CRM." : "Nothing is emailed while this is off."}>
          <Switch checked={emailOn} disabled={busy} label={emailOn ? "On" : "Off"} onChange={(next) => (next ? setConfirming(true) : void persist({ approval_email_enabled: false }, () => undefined))} />
        </SettingRow>
        <SettingRow label="Add email replies to the request as notes" description={repliesOn ? `On: a reply to an approval email from an approver, the person who asked or someone copied is added to the request as a note.${emailOn ? "" : " It does nothing while approval emails are off."} A reply never approves or rejects anything.` : "Off: replies to approval emails are not read. When on, only works while approval emails are on too. A reply never approves or rejects anything."}>
          <Switch checked={repliesOn} disabled={busy} label={repliesOn ? "Replies as notes on" : "Replies as notes off"} onChange={(next) => (next ? setConfirmingReplies(true) : void persist({ approval_email_reply_capture_enabled: false }, () => undefined))} />
        </SettingRow>
        <SettingRow label="Copied on approval emails" description="Teammates who get a copy of every approval email. Only used when emails are on." stacked>
          <MultiSelect label="People" options={(team ?? []).map((person) => ({ value: person.id, label: person.name }))} value={draft.cc} onChange={(cc) => setDraft({ ...draft, cc })} />
        </SettingRow>
        {KINDS.map(([kind, label]) => (
          <SettingRow key={kind} label={label} description="Who answers it, and how. With nobody named, any admin answers." stacked>
            <div className="flex flex-col gap-2" data-kind={kind}>
              <Segmented<Mode> label={`${label}: how it is answered`} value={draft.mode[kind] ?? "sequence"} onChange={(mode) => setDraft({ ...draft, mode: { ...draft.mode, [kind]: mode } })} options={[{ value: "sequence", label: "In order", hint: "One approver after another" }, { value: "all", label: "All, any order", hint: "Every approver answers, in any order" }]} />
              <ol className="flex flex-col gap-1">
                {steps(kind).map((step, index) => (
                  <li key={stepKey(step)} className="flex items-center gap-1 text-sm">
                    <span className="w-5 text-fg-muted tabular-nums">{index + 1}.</span>
                    <span className="min-w-0 flex-1 truncate">{nameOf(step)}</span>
                    <Button size="sm" variant="ghost" aria-label={`Move ${nameOf(step)} up`} disabled={index === 0} onClick={() => move(kind, index, -1)}><ArrowUp aria-hidden className="size-3.5" /></Button>
                    <Button size="sm" variant="ghost" aria-label={`Move ${nameOf(step)} down`} disabled={index === steps(kind).length - 1} onClick={() => move(kind, index, 1)}><ArrowDown aria-hidden className="size-3.5" /></Button>
                    <Button size="sm" variant="ghost" aria-label={`Remove ${nameOf(step)}`} onClick={() => setSteps(kind, steps(kind).filter((_, at) => at !== index))}><X aria-hidden className="size-3.5" /></Button>
                  </li>
                ))}
              </ol>
              <Select aria-label={`Add an approver to ${label}`} value="" onChange={(change) => add(kind, change.target.value)} className="w-64">
                <option value="">Add an approver…</option>
                <optgroup label="Teammates">
                  {(team ?? []).map((person) => (
                    <option key={person.id} value={`u:${person.id}`}>{person.name}</option>
                  ))}
                </optgroup>
                <optgroup label="Anyone with a role">
                  {ROLES.map(([role, roleLabel]) => (
                    <option key={role} value={`r:${role}`}>{roleLabel}</option>
                  ))}
                </optgroup>
              </Select>
            </div>
          </SettingRow>
        ))}
      </SettingsCard>
      <Dialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Turn on approval emails?"
        description="Emails to approvers will start: continue? Each new request, note and answer then emails the approvers (and anyone copied) a link back to the request."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
            <Button variant="primary" disabled={busy} onClick={() => void persist({ approval_email_enabled: true }, () => setConfirming(false))}>Yes, turn emails on</Button>
          </>
        }
      >
        {null}
      </Dialog>
      <Dialog
        open={confirmingReplies}
        onOpenChange={setConfirmingReplies}
        title="Add email replies to requests?"
        description="The CRM will start reading replies to approval emails in the mailbox they are sent from, and add each one to its request as a note: continue? A reply never approves or rejects anything; that is only done on the request page."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmingReplies(false)}>Cancel</Button>
            <Button variant="primary" disabled={busy} onClick={() => void persist({ approval_email_reply_capture_enabled: true }, () => setConfirmingReplies(false))}>Yes, add replies as notes</Button>
          </>
        }
      >
        {null}
      </Dialog>
    </>
  );
}
