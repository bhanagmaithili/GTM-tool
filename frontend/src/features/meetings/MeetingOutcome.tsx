import { useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { AssessmentCard } from "@/features/dealcycle/DealCycleCards";
import { NotesDialog } from "@/features/dealcycle/NotesDialog";
import { QualifyMeeting } from "@/features/plan/QualifyMeeting";
import { getGetDealCycleQueryKey, useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { MeetingDetail, MeetingOptions, TeamMember } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, Textarea, toast } from "@/shared/ui";
import { Block } from "./BriefSections";
import { phaseOf } from "./meetingTime";
import { OutcomeNextMoves } from "./OutcomeNextMoves";
import { NotetakerNotes } from "./NotetakerNotes";
import { Older } from "./OlderResearch";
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

/** The older /post-score write-up on the meetings that have one. Nothing writes these now. */
function OlderDebrief({ outcome: o }: { outcome: MeetingDetail["outcome"] }) {
  const scored = o.score !== null && o.score !== undefined;
  if (!scored && !o.went_right && !o.went_wrong && !o.minutes) return null;
  return (
    <Older title="Older debrief">
      {scored ? <p className="text-fg-muted">Score {o.score} / 100</p> : null}
      {o.went_right || o.went_wrong ? (
        <div className="grid gap-2.5 md:grid-cols-2">
          {o.went_right ? (
            <article className="rounded-lg border border-line p-3">
              <h4 className="mb-1 text-xs font-semibold tracking-wide text-success uppercase">What went right</h4>
              <p className="whitespace-pre-line text-fg">{o.went_right}</p>
            </article>
          ) : null}
          {o.went_wrong ? (
            <article className="rounded-lg border border-line p-3">
              <h4 className="mb-1 text-xs font-semibold tracking-wide text-danger uppercase">What to do better</h4>
              <p className="whitespace-pre-line text-fg">{o.went_wrong}</p>
            </article>
          ) : null}
        </div>
      ) : null}
      {o.minutes ? (
        <article className="rounded-lg border border-line p-3">
          <div className="mb-1 flex items-center gap-2">
            <h4 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">Minutes</h4>
            <Button size="sm" variant="ghost" className="ml-auto" onClick={() => void navigator.clipboard.writeText(o.minutes ?? "").then(() => toast.success("Minutes copied"))}>
              <Copy /> Copy
            </Button>
          </div>
          <p className="whitespace-pre-line text-fg">{o.minutes}</p>
        </article>
      ) : null}
    </Older>
  );
}

/** After the meeting: what happened, the Deal Assistant's read, the notetaker's notes and the rep's, and the moves that follow. */
export function MeetingOutcome({ meeting: m, options, actions, canEdit, now, team, meId, focusSignal = 0 }: Props) {
  const [notes, setNotes] = useState<string | null>(null);
  const choices = useRef<HTMLDivElement>(null);
  const [flash, setFlash] = useState(false);
  const [adding, setAdding] = useState(false);
  const queryClient = useQueryClient();
  const cycle = useGetDealCycle(m.deal?.id ?? "", { query: { enabled: Boolean(m.deal) } });
  // A recorded call has two rows, and the deal cycle follows the calendar one.
  const followed = cycle.data?.meetings.find((row) => row.meeting_id === m.id || row.meeting_id === m.twin_id);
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

  return (
    <div className="flex flex-col gap-6 py-5">
      <Block title="What happened?" hint={early ? "It hasn't started yet" : undefined}>
        {m.client_check ? <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">{m.client_check} It isn't counted as held until you say so.</p> : null}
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

      {canEdit && followed?.can_add_notes ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-accent/30 bg-accent/5 px-3 py-2 text-sm">
          <p className="min-w-0 flex-1 basis-60 text-fg">The Deal Assistant is waiting for this meeting's notes. It reads them, assesses the deal and drafts the follow-up for you to approve.</p>
          <Button size="sm" onClick={() => setAdding(true)}>
            Add notes
          </Button>
        </div>
      ) : null}

      {held || m.status === "no_show" ? <QualifyMeeting meetingId={m.id} /> : null}

      {cycle.data ? <AssessmentCard view={cycle.data} /> : null}
      {cycle.data?.assessment && m.deal ? (
        <Link to={`/deals/${m.deal.id}?tab=cycle`} className="-mt-4 text-xs text-accent hover:underline">
          Commitments and suggested updates are on the deal's Deal cycle tab
        </Link>
      ) : null}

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

      {o.next_steps ? (
        <Block title="Next steps">
          <p className="whitespace-pre-line rounded-lg border border-line p-3 text-sm text-fg">{o.next_steps}</p>
        </Block>
      ) : null}

      <RecordingInsights meeting={m} />

      <OlderDebrief outcome={o} />

      {adding && followed ? (
        <NotesDialog
          meetingId={followed.meeting_id}
          title={followed.title ?? m.title}
          onClose={() => setAdding(false)}
          onDone={() => {
            if (m.deal) void queryClient.invalidateQueries({ queryKey: getGetDealCycleQueryKey(m.deal.id) });
            actions.refresh(m.id);
          }}
        />
      ) : null}
    </div>
  );
}
