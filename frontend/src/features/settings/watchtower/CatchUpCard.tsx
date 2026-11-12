import { Linkedin } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { useAnswerSuggestion, useCatchUp, useOpenSteps, useStepAction, useSuggestions, type CatchUp, type OpenReason, type OpenStep, type Suggestion, type SuggestionKind } from "./catchUp";

const CHANNEL = { connect: "Connection request", message: "Message" } as const;

/** What was and wasn't confirmed, in a sentence. */
const REASON: Record<OpenReason, string> = {
  marked_sent_not_seen: "You pressed Mark sent, and Watchtower hasn't seen it on LinkedIn.",
  opened_not_seen: "You opened the LinkedIn link, and Watchtower hasn't seen it sent.",
  approved_not_sent: "Approved, but never opened.",
};

const SEEN_AS: Record<SuggestionKind, string> = { invite: "a pending invitation", connected: "a connection", message: "a conversation" };

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const when = (at: string | null) => (at ? `last ${formatRelative(at)}` : "none yet");

function Status({ view }: { view: CatchUp }) {
  const old = view.version !== null && view.version.localeCompare(view.min_version, undefined, { numeric: true }) < 0;
  return (
    <ul data-tour="catchup-status" className="flex flex-col gap-1 px-4 py-3 text-sm">
      <li>
        <span className="font-medium text-fg">Sent invitations: </span>
        <span className="text-fg-muted">
          {count(view.invitations_received, "invitation", "invitations")} on your last read, {when(view.invitations_last_at)}.
        </span>
      </li>
      <li>
        <span className="font-medium text-fg">Conversations: </span>
        <span className="text-fg-muted">
          {count(view.conversations_received, "has", "have")} reached the CRM, {count(view.conversations_matched, "with a prospect", "with prospects")}, {when(view.conversations_last_at)}.
        </span>
      </li>
      {view.backfilled ? (
        <li>
          <span className="font-medium text-fg">Added from outside the CRM: </span>
          <span className="text-fg-muted">{count(view.backfilled, "LinkedIn touch", "LinkedIn touches")} on prospects, from what you did on LinkedIn yourself.</span>
        </li>
      ) : null}
      <li>
        <span className="font-medium text-fg">Watchtower: </span>
        {old ? (
          <span className="text-warning">
            {view.version} is too old. Update to {view.min_version} or later.
          </span>
        ) : (
          <span className="text-fg-muted">
            {view.version ? `${view.version} (needs ${view.min_version} or later)` : "not heard from yet"}
            {view.version && !view.running ? ". Not heard from in the last 3 days: open Chrome and the CRM." : ""}
          </span>
        )}
      </li>
      <li>
        <span className="font-medium text-fg">Message monitor: </span>
        <span className="text-fg-muted">
          {view.monitor_on ? `on, ${when(view.monitor_last_at)}` : "off. Switch it on in Watchtower's popup, then click through your newest conversations."}
        </span>
      </li>
    </ul>
  );
}

function Step({ step, busy, onAct }: { step: OpenStep; busy: boolean; onAct: (action: "mark-sent" | "redo") => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
      <div className="min-w-0 flex-1 basis-64">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-fg">
          <span className="min-w-0 break-words">{step.name}</span>
          <Badge tone="neutral">{CHANNEL[step.channel]}</Badge>
        </p>
        <p className="mt-0.5 text-xs break-words text-fg-muted">
          {REASON[step.reason]} Waiting since {formatDate(step.since)}.
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5" data-tour="catchup-step-actions">
        <Button size="sm" disabled={busy} onClick={() => onAct("mark-sent")}>
          I did this on LinkedIn
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAct("redo")}>
          Redo
        </Button>
      </div>
    </li>
  );
}

function SuggestionRow({ item, busy, onAnswer }: { item: Suggestion; busy: boolean; onAnswer: (answer: "yes" | "no") => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
      <div className="min-w-0 flex-1 basis-64">
        <p className="text-sm font-medium text-fg">
          <span className="min-w-0 break-words">{item.name}</span>
          {item.company ? <span className="font-normal text-fg-muted"> at {item.company}</span> : null}
        </p>
        <p className="mt-0.5 text-xs break-words text-fg-muted">
          Seen on LinkedIn on {formatDate(item.seen_on ?? item.first_seen_at)} as {SEEN_AS[item.kind]}.
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        <Button size="sm" disabled={busy} onClick={() => onAnswer("yes")}>
          Yes
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAnswer("no")}>
          No
        </Button>
      </div>
    </li>
  );
}

/**
 * Where a rep stands after catching up with Watchtower: what has reached the CRM, and the LinkedIn steps it still hasn't seen.
 * "I did this on LinkedIn" is for a step the rep knows they sent; Redo puts the step back in Review & send. Only counts and the
 * rep's own steps are shown, never message text.
 */
export function CatchUpCard() {
  const status = useCatchUp();
  const open = useOpenSteps();
  const act = useStepAction();
  const suggested = useSuggestions();
  const answer = useAnswerSuggestion();
  const icon = <Linkedin aria-hidden className="size-4 text-fg-muted" />;
  if (status.isLoading) return <Skeleton className="h-40" />;
  if (status.error || !status.data) return <ErrorState title="LinkedIn catch-up didn't load" />;
  const view = status.data;
  const steps = open.data?.items ?? [];
  const choose = (step: OpenStep, action: "mark-sent" | "redo") =>
    act.mutate(
      { id: step.step_id, action },
      {
        onSuccess: () => {
          void open.refetch();
          toast.success(action === "mark-sent" ? "Marked as sent" : "Back in Review & send", { description: step.name });
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
      },
    );
  const guesses = suggested.data?.items ?? [];
  const reply = (item: Suggestion, said: "yes" | "no") =>
    answer.mutate(
      { id: item.id, answer: said },
      {
        onSuccess: () => {
          void suggested.refetch();
          void open.refetch();
          toast.success(said === "yes" ? "Saved: that's them" : "Noted: not them", { description: item.name });
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
      },
    );
  if (!view.reported) {
    return (
      <SettingsCard tour="catchup-card" title="LinkedIn catch-up" icon={icon} status={<Badge tone="neutral">Catching up</Badge>}>
        <EmptyState
          className="py-6"
          title="Catching up"
          description="Watchtower hasn't reported yet. Open LinkedIn's Sent invitations page and scroll to the bottom; click through your newest conversations."
        />
      </SettingsCard>
    );
  }
  return (
    <SettingsCard
      tour="catchup-card"
      title="LinkedIn catch-up"
      icon={icon}
      description="What Watchtower has told the CRM, and the LinkedIn steps it still hasn't seen. Only counts are kept: messages and people who aren't prospects are never stored."
    >
      <Status view={view} />
      {guesses.length ? (
        <div className="flex flex-col border-t border-line-subtle">
          <p className="px-4 py-2.5 text-sm font-medium text-fg">Is this them?</p>
          <p className="px-4 pb-2 text-xs text-fg-muted">
            Watchtower saw someone on LinkedIn who may be one of these people, and the CRM couldn't be sure. Yes counts it for them; No won't ask about that profile again.
          </p>
          <ul aria-label="Is this them?" className="divide-y divide-line-subtle border-t border-line-subtle">
            {guesses.map((item) => (
              <SuggestionRow key={item.id} item={item} busy={answer.isPending} onAnswer={(said) => reply(item, said)} />
            ))}
          </ul>
        </div>
      ) : null}
      <div className="flex flex-col">
        {open.error ? (
          <p className="px-4 py-2.5 text-sm text-fg-muted">The open steps didn't load. They refresh in a moment.</p>
        ) : (
          <p className="px-4 py-2.5 text-sm font-medium text-fg">{steps.length ? `${count(steps.length, "step", "steps")} still open after catch-up` : "Nothing is waiting"}</p>
        )}
        {steps.length ? (
          <>
            <p className="px-4 pb-2 text-xs text-fg-muted">Use I did this on LinkedIn only for a step you know you sent. Redo puts the step back in Review &amp; send.</p>
            <ul aria-label="Steps still open" className="divide-y divide-line-subtle border-t border-line-subtle">
              {steps.map((step) => (
                <Step key={step.step_id} step={step} busy={act.isPending} onAct={(action) => choose(step, action)} />
              ))}
            </ul>
          </>
        ) : !open.error ? (
          <p className="px-4 pb-3 text-xs text-fg-muted">Every LinkedIn step Watchtower has seen is confirmed.</p>
        ) : null}
      </div>
    </SettingsCard>
  );
}
