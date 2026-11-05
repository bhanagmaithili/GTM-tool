import { ArrowRight, SkipForward } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { EditDetailsLink } from "./EditDetailsLink";

import { LogTouchDialog, type TouchChannel } from "@/features/sequences/LogTouchDialog";
import { canEditProspect } from "@/features/prospects/access";
import { LocalTime, OptionTag } from "@/features/prospects/ProspectCells";
import { useGetCallOptions } from "@/shared/api/generated/calls/calls";
import type { ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { useGetProspect, useGetProspectOptions, useGetProspectReach } from "@/shared/api/generated/prospects/prospects";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Avatar, Button, Dialog, Kbd, Select, Skeleton, toast } from "@/shared/ui";
import { CallBrief } from "./CallBrief";
import { CallForm } from "./CallForm";
import { CallRecorder } from "./CallRecorder";
import { defaultFollowUp, groupDispositions, needsFollowUp, suggestedOutcome } from "./callRules";
import { ringMyPhone } from "./dial";
import type { Dialed } from "./CallButton";
import { DialBar } from "./DialBar";
import { useCountdown } from "./useCountdown";
import { useLogCall, type CallDraft } from "./useLogCall";
import { useRecorder } from "./useRecorder";

const FIVE_MINUTES = 5 * 60_000;

export interface CallTarget {
  prospectId: string | null;
  phone?: string | null;
  /** Logging a call on a deal: pick which stakeholder, and set the deal's next step. */
  deal?: { id: string; name: string; nextStep: string | null; stakeholders: { id: string; name: string; title: string | null }[] } | null;
  cadenceTaskId?: string;
  /** Opened by "Call": dial straight away (softphone and/or phone) and count down to recording. */
  dialOnOpen?: boolean;
}

interface Props {
  target: CallTarget | null;
  onClose: () => void;
  /** Power dialling: the next prospect with a phone in the rep's list; on Review & send, the next card of any type (53.5). */
  next?: { id: string; name: string; label?: string } | null;
  onAdvance?: (prospectId: string) => void;
}

const blankDraft = (outcome: string): CallDraft => ({ outcome, disposition: "", notes: "", followUp: "", nextStep: "" });

/** One call, start to finish: dial, read the brief, record, pick a disposition with one key, save, next. */
export function CallScreen({ target, onClose, next, onAdvance }: Props) {
  if (!target) return null;
  return <CallSession key={`${target.prospectId ?? "deal"}:${target.deal?.id ?? ""}`} target={target} onClose={onClose} next={next} onAdvance={onAdvance} />;
}

function CallSession({ target, onClose, next, onAdvance }: Props & { target: CallTarget }) {
  const now = useNow();
  const { data: me } = useMe();
  const { data: options } = useGetCallOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: prospectOptions } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const deal = target.deal ?? null;
  const [calleeId, setCalleeId] = useState(target.prospectId ?? deal?.stakeholders[0]?.id ?? null);
  const prospect = useGetProspect(calleeId ?? "", { query: { enabled: Boolean(calleeId) } });
  const p = prospect.data;
  const reach = useGetProspectReach(calleeId ?? "", { query: { enabled: Boolean(calleeId), staleTime: 30_000 } });
  const callOff = me?.impersonated_by ? "You're viewing as someone else, so this is read-only." : reach.data && !reach.data.call.live ? reach.data.call.reason : null;
  const [ringPhone, setRingPhone] = usePreference("calls.ring_phone", true);
  const [autoRecord, setAutoRecord] = usePreference("calls.auto_record", true);
  const [followUpHour] = usePreference("calls.follow_up_hour", 10);
  const [phone, setPhone] = useState(target.phone ?? "");
  const [touch, setTouch] = useState<TouchChannel | null>(null);
  const defaultOutcome = options?.outcomes.find((o) => o.flags?.default)?.value ?? "attempted";
  const [draft, setDraft] = useState<CallDraft>(() => blankDraft(defaultOutcome));
  const recorder = useRecorder(deal ? { dealId: deal.id, prospectId: calleeId ?? undefined } : { prospectId: calleeId ?? undefined });
  const { save, saving } = useLogCall(options, recorder, me?.id);
  const [dialed, setDialed] = useState<Dialed | null>(null);
  const countdown = useCountdown(() => void recorder.start());
  const dialled = useRef(false);

  const number = phone || p?.phone || "";
  useEffect(() => {
    if (!p || dialled.current || !target.dialOnOpen || reach.isPending || !me) return;
    dialled.current = true;
    const dialNumber = phone || p.phone;
    // Nothing starts by itself for someone who shouldn't be called.
    if (!dialNumber || callOff) return;
    if (ringPhone) void ringMyPhone(p.id, dialNumber, true);
    if (autoRecord) countdown.begin(10);
  }, [autoRecord, callOff, countdown, me, p, phone, reach.isPending, ringPhone, target.dialOnOpen]);

  const choose = (disposition: string) => {
    setDraft((current) => ({
      ...current,
      disposition,
      outcome: suggestedOutcome(options?.dispositions, disposition) ?? current.outcome,
      followUp: needsFollowUp(options?.dispositions, disposition) && !current.followUp ? defaultFollowUp(followUpHour) : current.followUp,
      nextStep: current.nextStep.trim() ? current.nextStep : (options?.next_steps.find((s) => s.value === disposition)?.label ?? ""),
    }));
  };

  const applySuggestion = (disposition: string, summary: string) => {
    if (disposition) choose(disposition);
    if (summary) setDraft((current) => (current.notes.trim() ? current : { ...current, notes: summary }));
  };

  // A finished recording pre-selects its AI disposition unless the rep already picked one.
  const ai = recorder.phase === "ready" ? recorder.recording : undefined;
  const applied = useRef<string | null>(null);
  useEffect(() => {
    if (!ai || applied.current === ai.id) return;
    applied.current = ai.id;
    if (!draft.disposition && ai.ai_disposition) applySuggestion(ai.ai_disposition, ai.ai_summary ?? "");
  });

  const submit = async (advance: boolean) => {
    if (!draft.disposition || saving) return;
    const done = await save(
      {
        prospect: p ? { id: p.id, name: p.name, status: p.status, accountId: p.account?.id ?? null } : null,
        deal: deal ? { id: deal.id, name: deal.name, nextStep: deal.nextStep } : null,
        cadenceTaskId: target.cadenceTaskId,
        statusOptions: prospectOptions?.statuses,
        tool: dialed?.tool,
        dialId: dialed?.dialId,
      },
      draft,
    );
    if (!done) return;
    if (advance && next && onAdvance) onAdvance(next.id);
    else onClose();
  };

  const requestClose = () => {
    if (recorder.busy) {
      toast.info("Stop the recording, or wait for the upload, before closing");
      return;
    }
    countdown.cancel();
    onClose();
  };

  // One key per disposition; ⌘/Ctrl+Enter saves (and moves on in a call block).
  // Re-subscribed each render, so the handler always sees the current draft.
  useEffect(() => {
    const shortcuts = new Map(groupDispositions(options?.dispositions ?? []).flatMap((g) => g.options.map(({ option, key }) => [key, option.value] as const)));
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        void submit(Boolean(next));
        return;
      }
      const field = (event.target as HTMLElement | null)?.closest("input, textarea, select, [contenteditable='true']");
      if (field || event.metaKey || event.ctrlKey || event.altKey) return;
      const value = shortcuts.get(event.key.toLowerCase());
      if (value) choose(value);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const canTouch = Boolean(p && canEditProspect(me, p));
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && requestClose()}
      side="right"
      className="w-[min(68rem,100vw)]"
      title={p ? <CalleeTitle prospect={p} /> : deal ? `Log a call on ${deal.name}` : "Call"}
      description={p ? <CalleeLine prospect={p} options={prospectOptions} now={now} /> : undefined}
      footer={
        <>
          {next?.name && onAdvance ? (
            <Button variant="ghost" disabled={recorder.busy} onClick={() => onAdvance(next.id)} className="mr-auto">
              <SkipForward /> Skip to {next.name}
            </Button>
          ) : null}
          <Button variant={next ? "secondary" : "primary"} disabled={!draft.disposition} loading={saving && !next} onClick={() => void submit(false)}>
            Save call
          </Button>
          {next && onAdvance ? (
            <Button variant="primary" data-tour="call-save-next" disabled={!draft.disposition} loading={saving} onClick={() => void submit(true)}>
              {next.label ?? <>Save &amp; call {next.name.split(" ")[0]}</>} <ArrowRight /> <Kbd className="max-sm:hidden">⌘↵</Kbd>
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {deal ? (
          <Select aria-label="Who you called" value={calleeId ?? ""} onChange={(event) => setCalleeId(event.target.value || null)} className="max-w-sm">
            <option value="">Nobody in particular</option>
            {deal.stakeholders.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
                {person.title ? ` · ${person.title}` : ""}
              </option>
            ))}
          </Select>
        ) : null}
        {p ? <DialBar prospect={p} phone={number} onPhone={setPhone} settings={{ ringPhone, autoRecord, setRingPhone, setAutoRecord }} onTouch={setTouch} canTouch={canTouch} callOff={callOff} onDialed={setDialed} /> : null}
        {callOff ? (
          <p role="alert" className="rounded-lg bg-warning-soft px-3 py-2 text-sm text-fg">
            {callOff} No call starts from here. You can still log one they made to you.
          </p>
        ) : null}
        {countdown.seconds !== null ? (
          <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg bg-success-soft px-3 py-2 text-sm">
            <span className="font-medium text-fg">Recording starts in {countdown.seconds}s</span>
            <span className="text-fg-muted">Get ready, or stop it before it begins.</span>
            <span className="flex-1" />
            <Button size="sm" variant="ghost" onClick={countdown.cancel}>
              Don&apos;t record
            </Button>
            <Button size="sm" onClick={countdown.skip}>
              Start now
            </Button>
          </div>
        ) : null}
        <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div className="order-2 lg:order-1">
            {p ? <div data-tour="call-brief"><CallBrief prospect={p} options={options} now={now} /></div> : calleeId ? <Skeleton className="h-40" /> : <p className="text-sm text-fg-muted">Pick who you called to see their brief.</p>}
          </div>
          <div className="order-1 flex flex-col gap-4 lg:order-2">
            <CallRecorder recorder={recorder} dispositions={options?.dispositions} onUseSuggestion={applySuggestion} />
            <CallForm options={options} draft={draft} onChange={(patch) => setDraft((current) => ({ ...current, ...patch }))} onDisposition={choose} forDeal={Boolean(deal)} />
          </div>
        </div>
      </div>
      {p ? <LogTouchDialog channel={touch} prospect={p} dealId={deal?.id} onClose={() => setTouch(null)} /> : null}
    </Dialog>
  );
}

function CalleeTitle({ prospect: p }: { prospect: ProspectDetail }) {
  return (
    <span className="flex items-center gap-2.5">
      <Avatar name={p.name} size="lg" />
      <Link to={`/prospects/${p.id}`} className="hover:underline">
        {p.name || "Unnamed prospect"}
      </Link>
    </span>
  );
}

function CalleeLine({ prospect: p, options, now }: { prospect: ProspectDetail; options: ProspectOptions | undefined; now: Date }) {
  return (
    <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
      <span>{[p.title, p.account?.name].filter(Boolean).join(" · ") || "No title"}</span>
      {p.timezone ? <LocalTime timezone={p.timezone} source={p.timezone_source} now={now} /> : null}
      {p.status ? <OptionTag options={options?.statuses} value={p.status} dot /> : null}
      <span className="text-xs">{p.calls ? `${p.calls} ${p.calls === 1 ? "call" : "calls"} so far` : "First call"}</span>
      <EditDetailsLink prospectId={p.id} tour="call-edit-details" />
    </span>
  );
}
