import { ExternalLink, RefreshCw, SkipForward } from "lucide-react";
import { useState } from "react";

import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";
import { gmailDraft, safeLinkedIn } from "@/features/prospects/links";
import { outreachStepDoneByHand, outreachTaskDoneByHand, retryOutreachStep, retryOutreachTask, skipOutreachStep, skipOutreachTask } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

export interface NeedsYouStep {
  kind?: "step" | "task";
  id: string;
  channel: string;
  name: string;
  email?: string | null;
  linkedin_url?: string | null;
  subject?: string | null;
  body?: string | null;
  reason_code?: string | null;
}

// When the words are the problem, they can change them before it goes again.
const WORDS_PROBLEM = new Set(["note_too_long", "note_limit"]);
// A Not a fit account or a rejected person: nothing goes to them, by hand either, so it's Pause (or end the campaign). No Skip (Rakesh, 4 Nov).
const NOT_TO_SEND = "not_a_fit";

/** Retry, Do it by hand or Skip (spec 40.6). Retry and by hand are sending, so an out-of-date Watchtower stops them. */
export function NeedsYouActions({ step, onDone, skip = true }: { step: NeedsYouStep; onDone: () => void; /** Off on Review & send's cards (4 Nov 2026), where Pause takes its place. */ skip?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const watchtower = useWatchtowerGate();
  const task = step.kind === "task";
  const email = step.channel === "email" || step.channel === "reply_email";

  const act = async (work: () => Promise<unknown>, fallback: string) => {
    setBusy(true);
    try {
      await work();
      setEditing(null);
      setAsking(false);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const retry = (text?: string) => {
    if (!watchtower.pass()) return;
    void act(() => (task ? retryOutreachTask(step.id) : retryOutreachStep(step.id, { text: text ?? null })), "It didn't go back on the queue");
  };
  const byHand = () => {
    if (!watchtower.pass()) return;
    const words = step.body ?? "";
    if (words) void navigator.clipboard?.writeText(words).catch(() => undefined);
    const profile = safeLinkedIn(step.linkedin_url);
    const url = email ? gmailDraft({ to: step.email ? [step.email] : [], subject: step.subject, body: words }) : profile;
    if (url) window.open(url, "_blank", "noopener,noreferrer");
    setAsking(true);
  };

  const held = step.reason_code === NOT_TO_SEND;

  return (
    <>
      {held ? null : (
        <>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => (step.reason_code && WORDS_PROBLEM.has(step.reason_code) ? setEditing(step.body ?? "") : retry())}>
            <RefreshCw aria-hidden className="size-3.5" /> Retry
          </Button>
          <Button size="sm" disabled={busy} onClick={byHand}>
            Do it by hand <ExternalLink aria-hidden className="size-3" />
          </Button>
        </>
      )}
      {skip && !held ? (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => (task ? skipOutreachTask(step.id) : skipOutreachStep(step.id)), "It wasn't skipped")}>
          <SkipForward aria-hidden className="size-3.5" /> Skip
        </Button>
      ) : null}
      {editing !== null ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setEditing(null)}
          title={`Edit the note to ${step.name}`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} onClick={() => retry(editing)}>
                Retry with these words
              </Button>
            </>
          }
        >
          <Field label="Note" hint={`${editing.length} characters. These words go when you press Retry.`}>
            <Textarea rows={6} value={editing} onChange={(event) => setEditing(event.target.value)} />
          </Field>
        </Dialog>
      ) : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Done?"
          description={`The ${email ? "email" : "note"} is copied${email ? " and open in Gmail" : ""}. Say when it's gone, and it's logged as done by hand.`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setAsking(false)}>
                Not yet
              </Button>
              <Button variant="primary" loading={busy} onClick={() => void act(() => (task ? outreachTaskDoneByHand(step.id, {}) : outreachStepDoneByHand(step.id, {})), "It wasn't logged")}>
                Yes, it went
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg">It won't be sent again.</p>
        </Dialog>
      ) : null}
      {watchtower.notice}
    </>
  );
}
