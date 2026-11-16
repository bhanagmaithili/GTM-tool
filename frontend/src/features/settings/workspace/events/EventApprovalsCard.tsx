import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, BadgeCheck, X } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetEventConfigQueryKey, saveEventConfig, useGetEventConfig } from "@/shared/api/generated/events/events";
import type { ApprovalStepIn, EventConfig } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, ErrorState, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

type Mode = "sequence" | "all";
interface Draft {
  chain: Record<string, ApprovalStepIn[]>;
  mode: Record<string, Mode>;
  cc: string[];
}

const KINDS: [string, string][] = [["qualification", "Qualification"], ["commercial", "Commercial"], ["finance", "Finance"], ["expense", "Small requests (booth, shipping, gifts, travel)"]];
const ROLES: [string, string][] = [["admin", "Admins"], ["marketing_head", "Head of marketing"], ["sales_head", "Head of sales"], ["marketing", "Marketing"], ["finance", "Finance"]];
const MODES: [Mode, string, string][] = [
  ["sequence", "In order", "One approver after another, from the top of the list."],
  ["all", "All, any order", "Every approver on the list answers, in any order."],
];
const GONE = "no longer on the team";
const ICON_BUTTON = "size-9 shrink-0 px-0";

const draftOf = (config: EventConfig): Draft => ({ chain: { ...(config.approval_chain ?? {}) }, mode: { ...(config.approval_mode ?? {}) }, cc: [...(config.approval_email_cc ?? [])] });
const stepKey = (step: ApprovalStepIn) => (step.user_id ? `u:${step.user_id}` : `r:${step.role}`);
const humanise = (key: string) => {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Unknown role";
};

/**
 * Admins only: the event approval settings that were API-only until now. The email switch ships OFF, saves on its own and asks
 * before it is turned on. Who is copied, how each kind of request is answered (in order, or all of them in any order) and who
 * answers it are saved together with one Save. Saving the order never touches the switch, and nothing here sends anything.
 */
export function EventApprovalsCard() {
  const queryClient = useQueryClient();
  const query = useGetEventConfig();
  const { data: team } = useListTeamMembers();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmingReplies, setConfirmingReplies] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (query.data) setDraft((current) => current ?? draftOf(query.data));
  }, [query.data]);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Event approvals didn't load" />;
  const config = query.data;
  const names = new Map((team ?? []).map((person) => [person.id, person.name]));
  const personName = (id: string) => names.get(id) ?? `Former teammate (${GONE})`;
  const nameOf = (step: ApprovalStepIn) => (step.user_id ? personName(step.user_id) : (ROLES.find(([role]) => role === step.role)?.[1] ?? humanise(step.role ?? "")));
  const isGone = (step: ApprovalStepIn) => Boolean(step.user_id) && !names.has(step.user_id as string);
  const clean = (chain: Record<string, ApprovalStepIn[]>) => Object.fromEntries(Object.entries(chain).map(([kind, steps]) => [kind, steps.map((step) => (step.user_id ? { user_id: step.user_id } : { role: step.role }))]));
  const persist = async (change: Parameters<typeof saveEventConfig>[0], then: (next: EventConfig) => void, saidSo?: string) => {
    setBusy(true);
    setError(null);
    try {
      const next = await saveEventConfig(change);
      queryClient.setQueryData(getGetEventConfigQueryKey(), next);
      then(next);
      if (saidSo) toast.success(saidSo);
    } catch (failure) {
      const message = isApiError(failure) ? failure.message : "That didn't save.";
      setError(message);
      toast.error(message);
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
  const tasksOn = config.tasks_enabled ?? false;
  const emailOn = config.approval_email_enabled ?? false;
  const repliesOn = config.approval_email_reply_capture_enabled ?? false;
  const NEEDS_EMAIL = "Needs the email switch above to be ON first.";
  const askReplies = () => {
    if (!emailOn) {
      setError(NEEDS_EMAIL);
      toast.error(NEEDS_EMAIL);
      return;
    }
    setError(null);
    setConfirmingReplies(true);
  };
  const modeOf = (kind: string): string => draft.mode[kind] ?? "sequence";
  const summary = (kind: string) => {
    const count = steps(kind).length;
    if (!count) return "No one listed";
    return `${count} ${count === 1 ? "approver" : "approvers"}, ${modeOf(kind) === "all" ? "any order" : "in order"}`;
  };
  return (
    <>
      <SettingsCard
        tour="event-settings-card"
        title="Event approvals"
        icon={<BadgeCheck aria-hidden className="size-4 text-fg-muted" />}
        description="Who answers each kind of event approval request, and whether approvers are emailed about one. Saving here never sends anything."
        save={{ dirty, saving: busy, onSave: () => void persist({ approval_chain: clean(draft.chain), approval_mode: draft.mode, approval_email_cc: draft.cc }, (next) => setDraft(draftOf(next)), "Approval settings saved."), onDiscard: () => setDraft(saved) }}
      >
        {error ? (
          <p role="alert" className="px-4 py-2.5 text-sm break-words text-danger">
            Not saved: {error}
          </p>
        ) : null}
        <SettingRow label="Event tasks" description={tasksOn ? "On: an event item with an owner and a due date gets a task on the owner's My day and Tasks. Nothing is sent outside Beacon." : "Off: event items show their owner and date, but no tasks are made. When on, an item with an owner and a due date gets a task on the owner's My day. Nothing is sent outside Beacon."} stacked>
          <div className="flex items-center gap-3" data-tour="event-settings-tasks">
            <Switch checked={tasksOn} disabled={busy} label={tasksOn ? "Tasks on" : "Tasks off"} onChange={(next) => void persist({ tasks_enabled: next }, () => undefined, next ? "Event tasks are on." : "Event tasks are off.")} />
            <span data-testid="tasks-state" className={tasksOn ? "text-sm font-semibold text-accent" : "text-sm font-medium text-fg-muted"}>
              {tasksOn ? "Tasks are ON" : "Tasks are OFF"}
            </span>
          </div>
          <p className="mt-1.5 text-xs text-fg-muted">This switch saves by itself, right away. It is not part of the Save below.</p>
        </SettingRow>
        <SettingRow label="Email approvers about a request" description={emailOn ? "On: approvers get an email with a link to the request. Approving is always done in the CRM." : "Nothing is emailed while this is off."} stacked>
          <div className="flex items-center gap-3" data-tour="event-settings-email">
            <Switch checked={emailOn} disabled={busy} label={emailOn ? "On" : "Off"} onChange={(next) => (next ? setConfirming(true) : void persist({ approval_email_enabled: false }, () => undefined, "Approval emails are off."))} />
            <span data-testid="email-state" className={emailOn ? "text-sm font-semibold text-accent" : "text-sm font-medium text-fg-muted"}>
              {emailOn ? "Emails are ON" : "Emails are OFF"}
            </span>
          </div>
          <p className="mt-1.5 text-xs text-fg-muted">This switch saves by itself, right away. It is not part of the Save below.</p>
        </SettingRow>
        <SettingRow label="Add replies to approval emails as notes" description={repliesOn ? "On: a reply to an approval email from an approver, the person who asked or someone copied is added to the request as a note. A reply never approves or rejects anything." : "Off: replies to approval emails are not read. A reply never approves or rejects anything."} stacked>
          <div className="flex items-center gap-3" data-tour="event-settings-replies">
            <Switch checked={repliesOn} disabled={busy} label={repliesOn ? "Replies as notes on" : "Replies as notes off"} onChange={(next) => (next ? askReplies() : void persist({ approval_email_reply_capture_enabled: false }, () => undefined, "Replies are no longer added as notes."))} />
            <span data-testid="replies-state" className={repliesOn ? "text-sm font-semibold text-accent" : "text-sm font-medium text-fg-muted"}>
              {repliesOn ? "Replies are ON" : "Replies are OFF"}
            </span>
          </div>
          {emailOn ? null : <p data-testid="replies-needs-email" className="mt-1.5 text-xs text-fg-muted">{NEEDS_EMAIL}</p>}
          <p className="mt-1.5 text-xs text-fg-muted">An admin must reconnect the sending mailbox with read access for replies to be captured.</p>
          <p className="mt-1.5 text-xs text-fg-muted">This switch saves by itself, right away. It is not part of the Save below.</p>
        </SettingRow>
        <SettingRow label="Copied on approval emails" description="Teammates who get a copy of every approval email. Only used when emails are on." stacked>
          <div className="flex flex-col gap-2" data-testid="cc-list">
            {draft.cc.length === 0 ? (
              <p className="text-sm text-fg-muted">Nobody is copied</p>
            ) : (
              <ul className="flex flex-col gap-1">
                {draft.cc.map((id) => (
                  <li key={id} className="flex items-center gap-2 rounded-md border border-line-subtle px-2 py-1 text-sm">
                    <span className={`min-w-0 flex-1 break-words ${names.has(id) ? "" : "text-fg-muted italic"}`}>{personName(id)}</span>
                    <Button size="sm" variant="ghost" className={ICON_BUTTON} aria-label={`Remove ${personName(id)} from the copy list`} onClick={() => setDraft({ ...draft, cc: draft.cc.filter((other) => other !== id) })}>
                      <X aria-hidden className="size-4" />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            <label className="flex flex-col gap-1 text-xs text-fg-muted">
              Add someone to copy
              <Select aria-label="Add someone to copy" value="" onChange={(change) => change.target.value && setDraft({ ...draft, cc: [...draft.cc, change.target.value] })} className="w-full sm:max-w-sm">
                <option value="">Choose a teammate…</option>
                {(team ?? []).filter((person) => !draft.cc.includes(person.id)).map((person) => (
                  <option key={person.id} value={person.id}>{person.name}</option>
                ))}
              </Select>
            </label>
          </div>
        </SettingRow>
        {KINDS.map(([kind, label]) => {
          const current = modeOf(kind);
          const known = MODES.some(([value]) => value === current);
          const explain = MODES.find(([value]) => value === current)?.[2] ?? "This value is not one the CRM knows, so it is treated as In order.";
          const kindSteps = steps(kind);
          const picked = new Set(kindSteps.map(stepKey));
          return (
            <SettingRow key={kind} label={label} description={summary(kind)} stacked>
              <div className="flex flex-col gap-3" data-kind={kind}>
                <label className="flex flex-col gap-1 text-xs text-fg-muted">
                  How it is answered
                  <Select aria-label={`${label}: how it is answered`} value={current} onChange={(change) => setDraft({ ...draft, mode: { ...draft.mode, [kind]: change.target.value as Mode } })} className="w-full sm:max-w-sm">
                    {MODES.map(([value, text]) => (
                      <option key={value} value={value}>{text}</option>
                    ))}
                    {known ? null : <option value={current}>{`${current} (treated as In order)`}</option>}
                  </Select>
                  <span>{explain}</span>
                </label>
                {kind === "finance" ? <p className="text-xs break-words text-fg-muted">Name the Finance holder here, as a person and not a role, so Finance approvals wait only on them.</p> : null}
                {kindSteps.length === 0 ? (
                  <p role="note" className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm break-words text-fg">
                    With no one listed, any admin can decide it, but nobody is asked and nobody is emailed.
                  </p>
                ) : (
                  <ol className="flex flex-col gap-1" aria-label={`${label}: approvers${current === "all" ? ", in any order" : ", in order"}`}>
                    {kindSteps.map((step, index) => (
                      <li key={stepKey(step)} className="flex items-center gap-1 rounded-md border border-line-subtle px-2 py-1 text-sm">
                        <span className="w-6 shrink-0 text-fg-muted tabular-nums">{index + 1}.</span>
                        <span className="min-w-0 flex-1 break-words">
                          <span className={isGone(step) ? "text-fg-muted italic" : undefined}>{nameOf(step)}</span>
                          {step.role ? <span className="block text-xs text-fg-muted">Anyone with this role</span> : null}
                          {isGone(step) ? <span className="block text-xs text-fg-muted">They can't answer or be emailed. Remove them or add someone else.</span> : null}
                        </span>
                        <Button size="sm" variant="ghost" className={ICON_BUTTON} aria-label={`Move ${nameOf(step)} up`} disabled={index === 0} onClick={() => move(kind, index, -1)}><ArrowUp aria-hidden className="size-4" /></Button>
                        <Button size="sm" variant="ghost" className={ICON_BUTTON} aria-label={`Move ${nameOf(step)} down`} disabled={index === kindSteps.length - 1} onClick={() => move(kind, index, 1)}><ArrowDown aria-hidden className="size-4" /></Button>
                        <Button size="sm" variant="ghost" className={ICON_BUTTON} aria-label={`Remove ${nameOf(step)}`} onClick={() => setSteps(kind, kindSteps.filter((_, at) => at !== index))}><X aria-hidden className="size-4" /></Button>
                      </li>
                    ))}
                  </ol>
                )}
                <label className="flex flex-col gap-1 text-xs text-fg-muted">
                  Add an approver
                  <Select aria-label={`Add an approver to ${label}`} value="" onChange={(change) => add(kind, change.target.value)} className="w-full sm:max-w-sm">
                    <option value="">Choose a teammate or a role…</option>
                    <optgroup label="Teammates">
                      {(team ?? []).filter((person) => !picked.has(`u:${person.id}`)).map((person) => (
                        <option key={person.id} value={`u:${person.id}`}>{person.name}</option>
                      ))}
                    </optgroup>
                    <optgroup label="Anyone with a role">
                      {ROLES.filter(([role]) => !picked.has(`r:${role}`)).map(([role, roleLabel]) => (
                        <option key={role} value={`r:${role}`}>{roleLabel}</option>
                      ))}
                    </optgroup>
                  </Select>
                </label>
              </div>
            </SettingRow>
          );
        })}
      </SettingsCard>
      <Dialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Turn on approval emails?"
        description="Emails to approvers will start: continue?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
            <Button variant="primary" disabled={busy} onClick={() => void persist({ approval_email_enabled: true }, () => setConfirming(false), "Approval emails are on.")}>Yes, turn emails on</Button>
          </>
        }
      >
        <div className="flex flex-col gap-2 text-sm break-words text-fg-muted">
          <p>Each new request, note and answer will then email the approvers, and anyone copied, a link back to the request.</p>
          <p>Approving is always done in the CRM, never from the email. You can turn this off again here at any time.</p>
        </div>
      </Dialog>
      <Dialog
        open={confirmingReplies}
        onOpenChange={setConfirmingReplies}
        title="Add email replies to requests?"
        description="The CRM will start reading replies to approval emails in the mailbox they are sent from, and add each one to its request as a note: continue?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmingReplies(false)}>Cancel</Button>
            <Button variant="primary" disabled={busy} onClick={() => void persist({ approval_email_reply_capture_enabled: true }, () => setConfirmingReplies(false), "Replies are now added as notes.")}>Yes, add replies as notes</Button>
          </>
        }
      >
        <div className="flex flex-col gap-2 text-sm break-words text-fg-muted">
          <p>A reply never approves or rejects anything; that is only done on the request page.</p>
          <p>An admin must reconnect the sending mailbox with read access for replies to be captured. You can turn this off again here at any time.</p>
        </div>
      </Dialog>
    </>
  );
}
