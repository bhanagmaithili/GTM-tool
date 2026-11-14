import { AlertTriangle, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import type { TemplateDraft, TemplateVariable } from "@/shared/api/generated/model";
import { readWrittenTemplate, useGetTemplateWriter, writeTemplate } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Popover, PopoverContent, PopoverTrigger, Textarea, toast } from "@/shared/ui";
import { aiPieces, type DraftStep } from "./stepCopy";

const POLL_MS = 5_000;
const MAX_WORDS = 2_000;

/** A small link under a step's own words: what each variable fills, in a pop-up that stays out of the way (Rakesh, 14 Nov). */
export function ViewVariables() {
  const state = useGetTemplateWriter({ query: { staleTime: 5 * 60_000 } }).data;
  const variables: TemplateVariable[] = state?.variables ?? [];
  if (!variables.length) return null;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" className="self-start text-xs text-fg-muted underline-offset-2 hover:text-fg hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          View variables
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80 p-3">
        <ul className="flex flex-col gap-1.5 text-xs" aria-label="Variables">
          {variables.map((one) => (
            <li key={one.key} className="flex flex-col">
              <code className="text-fg">{`{{${one.key}}}`}</code>
              <span className="text-fg-muted">{one.fills}</span>
            </li>
          ))}
          {state?.piece_help ? (
            <li className="flex flex-col border-t border-line-subtle pt-1.5">
              <code className="text-fg">{"{{ai: one sentence about their recent work}}"}</code>
              <span className="text-fg-muted">An AI piece. {state.piece_help}</span>
            </li>
          ) : null}
        </ul>
        <p className="mt-2 border-t border-line-subtle pt-2 text-xs text-fg-muted">{state?.when_blank}</p>
      </PopoverContent>
    </Popover>
  );
}

/** Under a step's own words: how many AI pieces it has, and what happens to them while the piece writer is switched off (Rakesh, 14 Nov). */
export function AiPieceCount({ step }: { step: DraftStep }) {
  const state = useGetTemplateWriter({ query: { staleTime: 60_000 } }).data;
  const count = aiPieces(step.kind === "email" ? step.body : step.notes).length;
  if (!count) return null;
  return (
    <p className="flex flex-col gap-0.5 text-xs text-fg-muted" data-tour="ai-pieces">
      <span>
        {count} AI piece{count === 1 ? "" : "s"}: written for each person. Everything else goes exactly as you wrote it.
      </span>
      {state && !state.pieces_ready ? (
        <span className="flex items-start gap-1.5 text-warning">
          <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
          AI pieces aren't switched on yet. You can save and publish, but each message from this step will be held for you to finish by hand.
        </span>
      ) : null}
    </p>
  );
}

interface Props {
  sequenceId: string;
  step: DraftStep;
  /** The step's place in the sequence, from 1. */
  number: number;
  /** An email before this one, and this one replies in its thread: it has no subject of its own. */
  inThread: boolean;
  onChange: (patch: Partial<DraftStep>) => void;
}

/** "Write with AI" on an email or LinkedIn step: the rep describes the template, the writer answers, and Convert to template puts it into
 * the step with the variables in place, to edit like any template. Nothing changes in the step until they convert. */
export function WriteWithAi({ sequenceId, step, number, inThread, onChange }: Props) {
  const state = useGetTemplateWriter({ query: { staleTime: 60_000 } }).data;
  const [open, setOpen] = useState(false);
  const [description, setDescription] = useState("");
  // What the rep adds when the writer says it needs more: it joins the description on the next ask.
  const [more, setMore] = useState("");
  const [asking, setAsking] = useState(false);
  const [draft, setDraft] = useState<TemplateDraft | null>(null);
  const channel = step.kind === "email" ? "email" : step.linkedin_category === "connection" ? "linkedin_connect" : "linkedin_message";
  const writing = draft?.status === "writing";
  const declined = draft?.status === "declined";
  const draftId = draft?.id;

  // While the writer is at work, look again every few seconds until it has answered.
  useEffect(() => {
    if (!writing || !draftId) return;
    const timer = window.setInterval(() => {
      readWrittenTemplate(draftId)
        .then(setDraft)
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [writing, draftId]);

  if (!state?.ready) return null;

  const ask = async () => {
    const words = (declined && more.trim() ? `${description.trim()}\n\n${more.trim()}` : description.trim()).slice(0, MAX_WORDS);
    setAsking(true);
    try {
      setDraft(await writeTemplate(sequenceId, { channel, description: words, step_number: number, in_thread: inThread && channel === "email" }));
      setDescription(words);
      setMore("");
    } catch (failed) {
      toast.error(isApiError(failed) ? failed.message : "The template writer couldn't be asked");
    } finally {
      setAsking(false);
    }
  };
  const convert = () => {
    if (!draft?.body) return;
    // The step becomes its own words: the template, with the variables in place, edited from here like any other.
    onChange(step.kind === "email" ? { ai_draft: false, body: draft.body, ...(inThread ? {} : { subject: draft.subject ?? "" }) } : { ai_draft: false, notes: draft.body });
    setDraft(null);
    setOpen(false);
    toast.success("It's in the step now", { description: "Edit it like any template. It isn't saved until the sequence is." });
  };

  if (!open) {
    return (
      <Button size="sm" variant="secondary" className="self-start" onClick={() => setOpen(true)}>
        <Sparkles aria-hidden /> Write with AI
      </Button>
    );
  }
  return (
    <div className="flex flex-col gap-2 rounded-md border border-line px-3 py-2.5" data-tour="write-with-ai">
      <label className="flex flex-col gap-1 text-sm text-fg">
        Describe the template you want
        <Textarea
          rows={3}
          maxLength={1400}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="For example: a short second follow-up for operations leaders who went quiet, friendly, ending with a question."
        />
      </label>
      <p className="text-xs text-fg-muted">
        It writes a template to keep, with variables like first name and company in place, and knows what Beacon does from the Sales Library. It is told nothing about any prospect: where you
        ask for something about each person, it leaves an AI piece that is written for them later.
      </p>
      {writing ? (
        <p role="status" className="text-sm text-fg-muted">
          Writing it… This takes up to a minute.
        </p>
      ) : draft?.status === "failed" ? (
        <p className="flex items-start gap-1.5 text-xs text-warning">
          <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
          {draft.note ?? "The writer didn't write this one."}
        </p>
      ) : declined ? (
        <div className="flex flex-col gap-2 rounded-md bg-surface-subtle px-2.5 py-2">
          <p className="text-sm text-fg">It hasn't written this yet. It needs more to go on:</p>
          <p className="text-sm font-medium text-fg">{draft?.note}</p>
          <label className="flex flex-col gap-1 text-sm text-fg">
            Add what's missing
            <Textarea rows={2} maxLength={600} value={more} onChange={(event) => setMore(event.target.value)} placeholder="Type it here, then Ask again. It is added to your description above." />
          </label>
        </div>
      ) : draft?.status === "written" ? (
        <div className="flex flex-col gap-1 rounded-md bg-surface-subtle px-2.5 py-2" aria-label="What the writer wrote">
          {draft.subject ? <p className="text-sm font-medium text-fg">{draft.subject}</p> : null}
          <p className="text-sm whitespace-pre-wrap text-fg">{draft.body}</p>
          {aiPieces(draft.body).length ? (
            <div className="mt-1 border-t border-line-subtle pt-1.5 text-xs text-fg-muted" aria-label="Fixed and written per person">
              <p>Written for each person, from what the CRM knows about them:</p>
              <ul className="list-disc pl-4">
                {aiPieces(draft.body).map((instruction, index) => (
                  <li key={index}>{instruction}</li>
                ))}
              </ul>
              <p>Everything else is fixed: it goes to everyone as written, with the variables filled in.</p>
            </div>
          ) : null}
          {draft.note ? <p className="mt-1 border-t border-line-subtle pt-1.5 text-xs text-fg-muted">The writer's note: {draft.note}</p> : null}
        </div>
      ) : null}
      <div className="flex flex-wrap items-center justify-end gap-1.5">
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setDraft(null);
            setOpen(false);
          }}
        >
          {draft?.status === "written" ? "Discard" : "Cancel"}
        </Button>
        <Button size="sm" variant={draft?.status === "written" ? "secondary" : "primary"} loading={asking} disabled={writing || description.trim().length < 10} onClick={() => void ask()}>
          <Sparkles aria-hidden /> {declined ? "Ask again" : draft && !writing ? "Write again" : "Write it"}
        </Button>
        {draft?.status === "written" ? (
          <Button size="sm" variant="primary" onClick={convert}>
            Convert to template
          </Button>
        ) : null}
      </div>
    </div>
  );
}
