import { ArrowRightLeft, ListPlus, Mail } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { StageMoveDialog } from "@/features/deals/StageMoveDialog";
import { useDealPatch } from "@/features/deals/useDealPatch";
import { NewTaskDialog } from "@/features/tasks/NewTaskDialog";
import { useGetDeal, useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { MeetingDetail, TeamMember } from "@/shared/api/generated/model";
import { Button, Input, Select } from "@/shared/ui";
import { Block } from "./BriefSections";
import { useReach } from "@/features/reach/reach";
import { theirEmails } from "./followUp";

interface Props {
  meeting: MeetingDetail;
  held: boolean;
  missed: boolean;
  canEdit: boolean;
  team: TeamMember[] | undefined;
  meId: string | undefined;
}

// After a held first meeting the deal usually moves from Discovery or Demo Scheduled to Discovery or Demo Done: that's the demos-done count.
const SUGGESTED_NEXT: Record<string, string> = { discovery_scheduled: "discovery_done", demo_scheduled: "demo_done", meeting_scheduled: "demo_done", p_first_meeting_scheduled: "p_first_meeting_done" };

/** What to do now: move the deal and set its next step when it was held; win them back when it wasn't. */
export function OutcomeNextMoves({ meeting: m, held, missed, canEdit, team, meId }: Props) {
  const deal = useGetDeal(m.deal?.id ?? "", { query: { enabled: Boolean(m.deal) } });
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const save = useDealPatch(m.deal?.id ?? "");
  const [moveTo, setMoveTo] = useState<string | null>(null);
  const [step, setStep] = useState("");
  const [task, setTask] = useState<string | null>(null);
  const d = deal.data;
  // Only a stage this workspace's pipeline has: the partner stages come from its own stage config.
  const next = d ? SUGGESTED_NEXT[d.stage] : undefined;
  const suggested = next && options?.stages.some((s) => s.id === next) ? next : undefined;
  const reach = useReach();
  const to = theirEmails(m.attendees);
  const record = m.deal ? { type: "deal" as const, id: m.deal.id, name: m.deal.name } : m.account ? { type: "company" as const, id: m.account.id, name: m.account.name } : undefined;
  if (!canEdit || (!held && !missed)) return null;

  return (
    <Block title="Next moves">
      <div className="flex flex-col gap-3 rounded-lg border border-line p-3 text-sm">
        {held && d ? (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-fg-muted">The deal is in</span>
              <span className="font-medium text-fg">{options?.stages.find((s) => s.id === d.stage)?.label ?? d.stage}</span>
              {suggested ? (
                <Button size="sm" variant="primary" onClick={() => setMoveTo(suggested)}>
                  <ArrowRightLeft /> Move to {options?.stages.find((s) => s.id === suggested)?.label ?? suggested}
                </Button>
              ) : null}
              <Select aria-label="Move the deal to" value="" onChange={(e) => e.target.value && setMoveTo(e.target.value)} className="h-7 w-auto">
                <option value="">{suggested ? "Another stage…" : "Move the deal…"}</option>
                {(options?.stages ?? [])
                  .filter((s) => s.id !== d.stage)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
              </Select>
            </div>
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (step.trim()) void save({ next_step: step.trim() }).then(() => setStep(""));
              }}
            >
              <span className="text-fg-muted">Next step: {d.next_step || "none yet"}</span>
              <Input value={step} onChange={(e) => setStep(e.target.value)} placeholder="What happens next, and when?" aria-label="The deal's next step" className="h-7 min-w-48 flex-1" />
              {!step && m.outcome.next_steps ? (
                <Button type="button" size="sm" variant="ghost" onClick={() => setStep((m.outcome.next_steps ?? "").split("\n")[0].slice(0, 240))}>
                  Use the meeting's
                </Button>
              ) : null}
              <Button type="submit" size="sm" disabled={!step.trim()}>
                Set next step
              </Button>
            </form>
          </>
        ) : null}
        {held && !m.deal ? <p className="text-fg-muted">Link the deal to move it on and set its next step from here.</p> : null}
        {missed ? <p className="text-fg">They didn't make it. Find another time while it's fresh.</p> : null}
        {m.deal && (held || m.status === "no_show") ? (
          <p className="text-fg-muted">
            {held ? "The Deal Assistant drafts the follow-up once the notes are in." : "The Deal Assistant drafts new times for you to approve."}{" "}
            <Link to="/review-send?tab=cycle" className="text-accent hover:underline">
              Review & send
            </Link>
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          {to.length ? (
            <Button
              size="sm"
              onClick={() =>
                reach.email({
                  to: to.join(", "),
                  dealId: m.deal?.id,
                  ...(missed ? { subject: `New time for ${m.title}?`, body: "Hi,\n\nSorry we missed each other today. Would one of these times work instead?\n\n- \n- \n\nThanks," } : { subject: `Thank you: ${m.title}` }),
                })
              }
            >
              <Mail /> {missed ? "Email them a new time" : "Email a thank-you"}
            </Button>
          ) : null}
          {record ? (
            <Button size="sm" onClick={() => setTask(missed ? `Reschedule ${m.title}` : `Follow up on ${m.title}`)}>
              <ListPlus /> {missed ? "Task to reschedule" : "Add a follow-up task"}
            </Button>
          ) : null}
        </div>
      </div>
      {d ? <StageMoveDialog move={moveTo ? { deal: d, to: moveTo } : null} options={options} onClose={() => setMoveTo(null)} /> : null}
      {task && record ? <NewTaskDialog team={team} meId={meId} record={record} initialTitle={task} onClose={() => setTask(null)} /> : null}
    </Block>
  );
}
