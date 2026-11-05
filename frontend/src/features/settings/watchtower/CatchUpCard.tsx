import { Linkedin } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { useCatchUp, useCatchUpStep, type CatchUp, type CatchUpStep } from "./catchUp";

const CHANNEL = { connect: "Connection request", message: "Message" } as const;

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const when = (at: string | null) => (at ? `last ${formatRelative(at)}` : "none yet");

function Status({ view }: { view: CatchUp }) {
  const old = view.version !== null && view.version.localeCompare(view.min_version, undefined, { numeric: true }) < 0;
  return (
    <ul data-tour="catchup-status" className="flex flex-col gap-1 px-4 py-3 text-sm">
      <li>
        <span className="font-medium text-fg">Sent invitations: </span>
        <span className="text-fg-muted">
          {count(view.invitations, "has", "have")} reached the CRM, {when(view.invitations_at)}.
        </span>
      </li>
      <li>
        <span className="font-medium text-fg">Conversations: </span>
        <span className="text-fg-muted">
          {count(view.conversations, "has", "have")} reached the CRM, {when(view.conversations_at)}.
        </span>
      </li>
      <li>
        <span className="font-medium text-fg">Watchtower: </span>
        {old ? (
          <span className="text-warning">
            {view.version} is too old. Update to {view.min_version} or later.
          </span>
        ) : (
          <span className="text-fg-muted">{view.version ? `${view.version} (needs ${view.min_version} or later)` : "not heard from yet"}</span>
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

function Step({ step, busy, onAct }: { step: CatchUpStep; busy: boolean; onAct: (action: "mark-sent" | "redo") => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
      <div className="min-w-0 flex-1 basis-64">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-fg">
          <span className="min-w-0 break-words">{step.prospect_name}</span>
          <Badge tone="neutral">{CHANNEL[step.channel]}</Badge>
        </p>
        <p className="mt-0.5 text-xs break-words text-fg-muted">
          {step.approved_at ? `Approved ${formatRelative(step.approved_at)}. ` : ""}
          {step.reason}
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

/**
 * Where a rep stands after catching up with Watchtower: what has reached the CRM, and the LinkedIn steps it still hasn't seen.
 * "I did this on LinkedIn" is for a step the rep knows they sent; Redo puts the step back in Review & send. Only counts and the
 * rep's own steps are shown. Annie and admins use it for a rep with ``userId`` (Settings → Agents & Workflows).
 */
export function CatchUpCard({ userId, name }: { userId?: string; name?: string }) {
  const query = useCatchUp(userId);
  const act = useCatchUpStep(userId);
  const who = name ?? "you";
  const title = name ? `LinkedIn catch-up: ${name}` : "LinkedIn catch-up";
  const icon = <Linkedin aria-hidden className="size-4 text-fg-muted" />;
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (query.error || !query.data) return <ErrorState title="LinkedIn catch-up didn't load" />;
  const view = query.data;
  const choose = (step: CatchUpStep, action: "mark-sent" | "redo") =>
    act.mutate(
      { id: step.id, action },
      {
        onSuccess: () => toast.success(action === "mark-sent" ? "Marked as sent" : "Back in Review & send", { description: step.prospect_name }),
        onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
      },
    );
  if (!view.reported) {
    return (
      <SettingsCard tour="catchup-card" title={title} icon={icon} status={<Badge tone="neutral">Catching up</Badge>}>
        <EmptyState
          className="py-6"
          title="Catching up"
          description={`Watchtower hasn't reported ${name ? `for ${name} ` : ""}yet. Open LinkedIn's Sent invitations page and scroll to the bottom; click through your newest conversations.`}
        />
      </SettingsCard>
    );
  }
  return (
    <SettingsCard
      tour="catchup-card"
      title={title}
      icon={icon}
      description={`What Watchtower has told the CRM, and the LinkedIn steps it still hasn't seen for ${who}. Only counts are kept: messages and people who aren't prospects are never stored.`}
    >
      <Status view={view} />
      <div className="flex flex-col">
        <p className="px-4 py-2.5 text-sm font-medium text-fg">
          {view.open_steps.length ? `${count(view.open_steps.length, "step", "steps")} still open after catch-up` : "Nothing is waiting"}
        </p>
        {view.open_steps.length ? (
          <>
            <p className="px-4 pb-2 text-xs text-fg-muted">
              Use I did this on LinkedIn only for a step {name ? "they know they" : "you know you"} sent. Redo puts the step back in Review &amp; send.
            </p>
            <ul aria-label="Steps still open" className="divide-y divide-line-subtle border-t border-line-subtle">
              {view.open_steps.map((step) => (
                <Step key={step.id} step={step} busy={act.isPending} onAct={(action) => choose(step, action)} />
              ))}
            </ul>
          </>
        ) : (
          <p className="px-4 pb-3 text-xs text-fg-muted">Every LinkedIn step Watchtower has seen is confirmed.</p>
        )}
      </div>
    </SettingsCard>
  );
}
