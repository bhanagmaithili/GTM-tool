import { AlertTriangle, Pencil, RotateCcw, SkipForward, Sparkles } from "lucide-react";
import { useEffect, useRef } from "react";

import type { RunView } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";
import { RUN_COLOR } from "./labels";
import type { TouchChannel } from "./LogTouchDialog";
import { StepActionButton } from "./StepActionButton";
import { KIND_ICON, KIND_TINT } from "./stepCopy";

const OPEN = ["scheduled", "waiting", "attention", "queued"];
const BESIDE_THE_CAMPAIGN = ["manual_task", "waiting_accept"];

interface Props {
  run: RunView;
  prospectId: string;
  /** Their sequence is still going, so steps can be acted on. */
  live: boolean;
  /** The step a link was sent to: it's brought into view and marked. */
  focused?: boolean;
  onReview: (runId: string) => void;
  onSkip: (runId: string) => void;
  onRetry: (runId: string) => void;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
  onChanged: () => void;
}

/** One step for one person: what it is, when it happened or will, the words, and what you can do about it. */
export function RunRow({ run, prospectId, live, focused = false, onReview, onSkip, onRetry, onCallStep, onTouchStep, onChanged }: Props) {
  const Icon = KIND_ICON[run.kind];
  const when = run.done_at ? formatDateTime(run.done_at) : run.due_at ? `Due ${formatDateTime(run.due_at)}` : null;
  const id = run.id;
  const manual = run.kind !== "email" && run.kind !== "instantly";
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (focused) row.current?.scrollIntoView?.({ block: "center" });
  }, [focused]);
  return (
    <li ref={row} className={cn("flex gap-3 py-3", run.status === "planned" && "opacity-70", focused && "-mx-2 rounded-md bg-accent-soft px-2")}>
      <span aria-hidden className={cn("mt-0.5 grid size-7 shrink-0 place-items-center rounded-md [&_svg]:size-3.5", KIND_TINT[run.kind])}>
        {Icon ? <Icon /> : null}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm text-fg">
            <span className="text-fg-subtle tabular-nums">{run.number}.</span> {run.summary}
          </span>
          <Tag color={RUN_COLOR[run.status] ?? "gray"}>{run.status_label}</Tag>
          {when ? <span className="text-xs text-fg-muted">{when}</span> : null}
        </div>
        {run.subject ? <p className="mt-1 truncate text-sm font-medium text-fg">{run.subject}</p> : null}
        {run.body ? <p className="mt-0.5 line-clamp-2 text-sm whitespace-pre-wrap text-fg-muted">{run.body}</p> : null}
        {run.attention || run.held ? (
          <p className="mt-1.5 flex items-start gap-1.5 text-xs text-warning">
            <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" /> {run.attention ?? run.held}
          </p>
        ) : null}
        {/* A held step never sends, so nothing here may act on it: LinkedIn logs a touch and completes the step (5 Nov 2026). */}
        {live && id && !run.held ? (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {run.kind === "email" && (run.can_send || run.can_edit) ? (
              <Button size="xs" variant={run.can_send ? "primary" : "secondary"} onClick={() => onReview(id)}>
                <Pencil /> {run.can_send ? "Review and send" : "Change it for them"}
              </Button>
            ) : null}
            {run.can_draft ? (
              <Button size="xs" variant="accent" onClick={() => onReview(id)}>
                <Sparkles /> Draft with Zippy
              </Button>
            ) : null}
            {manual && run.task_id && run.status === "waiting" ? (
              <StepActionButton step={{ type: run.kind }} taskId={run.task_id} prospectId={prospectId} onCall={onCallStep} onTouch={onTouchStep} onChanged={onChanged} size="xs" />
            ) : null}
            {run.status === "attention" || run.status === "failed" ? (
              <Button size="xs" onClick={() => onRetry(id)}>
                <RotateCcw /> Try again
              </Button>
            ) : null}
            {/* These sit beside the campaign: a manual LinkedIn step ends with its task and a message comes back when they accept, so skipping one mustn't move the campaign on. */}
            {/* A held step (Not a fit, finance title, deleted account) never sends, so it isn't skipped either: the rep pauses or ends the campaign. */}
            {OPEN.includes(run.status) && !BESIDE_THE_CAMPAIGN.includes(run.outcome ?? "") && !run.held ? (
              <Button size="xs" variant="ghost" onClick={() => onSkip(id)}>
                <SkipForward /> Skip
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}
