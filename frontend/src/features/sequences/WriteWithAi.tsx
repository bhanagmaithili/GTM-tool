import { AlertTriangle, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import type { TemplateDraft, TemplateVariable } from "@/shared/api/generated/model";
import { readWrittenTemplate, useGetTemplateWriter, writeTemplate } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Popover, PopoverContent, PopoverTrigger, Textarea, toast } from "@/shared/ui";
import type { DraftStep } from "./stepCopy";

const POLL_MS = 5_000;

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
        </ul>
        <p className="mt-2 border-t border-line-subtle pt-2 text-xs text-fg-muted">{state?.when_blank}</p>
      </PopoverContent>
    </Popover>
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
  const [asking, setAsking] = useState(false);
  const [draft, setDraft] = useState<TemplateDraft | null>(null);
  const channel = step.kind === "email" ? "email" : step.linkedin_category === "connection" ? "linkedin_connect" : "linkedin_message";
  const writing = draft?.status === "writing";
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
    setAsking(true);
    try {
      setDraft(await writeTemplate(sequenceId, { channel, description: description.trim(), step_number: number, in_thread: inThread && channel === "email" }));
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
          maxLength={1000}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="For example: a short second follow-up for operations leaders who went quiet, friendly, ending with a question."
        />
      </label>
      <p className="text-xs text-fg-muted">It writes a template with variables like first name and company in place. It is told nothing about any prospect.</p>
      {writing ? (
        <p role="status" className="text-sm text-fg-muted">
          Writing it… This takes up to a minute.
        </p>
      ) : draft?.status === "failed" ? (
        <p className="flex items-start gap-1.5 text-xs text-warning">
          <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
          {draft.note ?? "The writer didn't write this one."}
        </p>
      ) : draft?.status === "written" ? (
        <div className="flex flex-col gap-1 rounded-md bg-surface-subtle px-2.5 py-2" aria-label="What the writer wrote">
          {draft.subject ? <p className="text-sm font-medium text-fg">{draft.subject}</p> : null}
          <p className="text-sm whitespace-pre-wrap text-fg">{draft.body}</p>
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
          <Sparkles aria-hidden /> {draft && !writing ? "Write again" : "Write it"}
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
