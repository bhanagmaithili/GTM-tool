import { Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { QualifyMeeting } from "@/features/plan/QualifyMeeting";
import type { MeetingDetail, MeetingOptions, TeamMember } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, Textarea, toast } from "@/shared/ui";
import { Block } from "./BriefSections";
import { phaseOf } from "./meetingTime";
import { OutcomeNextMoves } from "./OutcomeNextMoves";
import { NotetakerNotes } from "./NotetakerNotes";
import { RecordingInsights } from "./RecordingInsights";
import type { MeetingActions } from "./useMeetingActions";

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  actions: MeetingActions;
  canEdit: boolean;
  now: Date;
  team: TeamMember[] | undefined;
  meId: string | undefined;
  /** Goes up each time "Log what happened" is clicked: the choices come into view, focused and briefly highlighted. */
  focusSignal?: number;
}

/** After the meeting: what happened, the notetaker's notes and the rep's, and the moves that follow. */
export function MeetingOutcome({ meeting: m, options, actions, canEdit, now, team, meId, focusSignal = 0 }: Props) {
  const [notes, setNotes] = useState<string | null>(null);
  const choices = useRef<HTMLDivElement>(null);
  const [flash, setFlash] = useState(false);
  useEffect(() => {
    if (!focusSignal || !choices.current) return;
    choices.current.scrollIntoView({ block: "center", behavior: "smooth" });
    choices.current.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus({ preventScroll: true });
    setFlash(true);
    const timer = window.setTimeout(() => setFlash(false), 1600);
    return () => window.clearTimeout(timer);
  }, [focusSignal]);
  const draft = notes ?? m.outcome.notes ?? "";
  const outcome = options?.outcomes.find((option) => option.value === m.status);
  const held = Boolean(outcome?.flags?.held);
  const missed = Boolean(outcome && !outcome.flags?.held && m.status !== "cancelled");
  const early = phaseOf(m.scheduled_at, now) === "later" || phaseOf(m.scheduled_at, now) === "soon";
  const saveNotes = () => {
    if (notes === null || notes === (m.outcome.notes ?? "")) return;
    void actions.save(m.id, { raw_notes: notes.trim() || null }, "Notes saved").then((ok) => ok && setNotes(null));
  };
  const o = m.outcome;
  const scored = o.score !== null && o.score !== undefined;

  return (
    <div className="flex flex-col gap-6 py-5">
      <Block title="What happened?" hint={early ? "It hasn't started yet" : undefined}>
        <div ref={choices} className={cn("grid grid-cols-2 gap-2 rounded-lg transition-shadow sm:grid-cols-4", flash && "ring-2 ring-accent ring-offset-4 ring-offset-surface")}>
          {(options?.outcomes ?? []).map((option) => {
            const active = option.value === m.status;
            return (
              <button
                key={option.value}
                type="button"
                disabled={!canEdit}
                aria-pressed={active}
                onClick={() => void actions.setOutcome(m.id, active ? "scheduled" : option.value, option.label, m.status)}
                className={cn(
                  "flex flex-col items-start rounded-lg border px-3 py-2 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60",
                  active ? "border-accent bg-accent-soft" : "border-line hover:bg-surface-raised",
                )}
              >
                <span className="text-sm font-medium text-fg">{option.label}</span>
                {option.hint ? <span className="text-xs text-fg-muted">{option.hint}</span> : null}
              </button>
            );
          })}
        </div>
        {m.status !== "scheduled" && canEdit ? <p className="text-xs text-fg-muted">Click the outcome again to clear it.</p> : null}
      </Block>

      {held || m.status === "no_show" ? <QualifyMeeting meetingId={m.id} /> : null}

      <OutcomeNextMoves meeting={m} held={held} missed={missed} canEdit={canEdit} team={team} meId={meId} />

      <NotetakerNotes
        notes={m.notetaker_notes ?? []}
        canUse={canEdit}
        onUse={(text) => void actions.save(m.id, { raw_notes: [draft.trim(), text.trim()].filter(Boolean).join("\n\n") }, "Added to your notes").then((ok) => ok && setNotes(null))}
      />

      <Block title="Notes">
        <Textarea
          rows={6}
          readOnly={!canEdit}
          value={draft}
          onChange={(e) => setNotes(e.target.value)}
          onBlur={saveNotes}
          placeholder={canEdit ? "What they said, what they care about, objections, who decides, what's next… Saved when you click away." : "No notes yet"}
        />
        {canEdit && !(m.notetaker_notes ?? []).length ? (
          <p className="text-xs text-fg-muted">Notes your notetaker emails you (Granola, Gemini, Otter, Fathom, Fireflies…) show up above by themselves.</p>
        ) : null}
      </Block>

      {scored || o.minutes || o.next_steps ? (
        <Block title="Debrief" hint={scored ? `Score ${o.score} / 100` : undefined}>
          <div className="grid gap-2.5 md:grid-cols-2">
            {o.went_right ? (
              <article className="rounded-lg border border-line p-3 text-sm">
                <h4 className="mb-1 text-xs font-semibold tracking-wide text-success uppercase">What went right</h4>
                <p className="whitespace-pre-line text-fg">{o.went_right}</p>
              </article>
            ) : null}
            {o.went_wrong ? (
              <article className="rounded-lg border border-line p-3 text-sm">
                <h4 className="mb-1 text-xs font-semibold tracking-wide text-danger uppercase">What to do better</h4>
                <p className="whitespace-pre-line text-fg">{o.went_wrong}</p>
              </article>
            ) : null}
            {o.next_steps ? (
              <article className="rounded-lg border border-line p-3 text-sm md:col-span-2">
                <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">Next steps</h4>
                <p className="whitespace-pre-line text-fg">{o.next_steps}</p>
              </article>
            ) : null}
          </div>
          {o.minutes ? (
            <article className="rounded-lg border border-line p-3 text-sm">
              <div className="mb-1 flex items-center gap-2">
                <h4 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">Minutes, ready to send</h4>
                <Button size="sm" variant="ghost" className="ml-auto" onClick={() => void navigator.clipboard.writeText(o.minutes ?? "").then(() => toast.success("Minutes copied"))}>
                  <Copy /> Copy
                </Button>
              </div>
              <p className="whitespace-pre-line text-fg">{o.minutes}</p>
            </article>
          ) : null}
        </Block>
      ) : null}

      <RecordingInsights meeting={m} />
    </div>
  );
}
