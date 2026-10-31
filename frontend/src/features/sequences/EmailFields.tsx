import { Sparkles } from "lucide-react";

import { Field, Input, Segmented, Switch, Textarea } from "@/shared/ui";
import { MergeChips } from "./MergeFields";
import { useFieldInsert } from "./useFieldInsert";
import type { DraftStep } from "./stepCopy";

interface Props {
  step: DraftStep;
  /** An email before this one: it can reply in the same thread. */
  afterEmail: boolean;
  /** The subject the thread started with, for "Re: …". */
  threadSubject: string | null;
  /** A reviewed campaign: always checked before it goes, and Studio drafts rather than Zippy. */
  reviewed?: boolean;
  onChange: (patch: Partial<DraftStep>) => void;
}

/** An email step: how it sends, its words with fields per person, and whether Zippy writes it for each person. */
export function EmailFields({ step, afterEmail, threadSubject, reviewed = false, onChange }: Props) {
  const threaded = afterEmail && step.thread_reply !== false;
  const zippy = typeof step.ai_instructions === "string";
  const { bind, insert } = useFieldInsert({
    ...(threaded ? {} : { subject: { value: step.subject ?? "", set: (subject: string) => onChange({ subject }) } }),
    body: { value: step.body ?? "", set: (body: string) => onChange({ body }) },
  });
  const review = step.email_mode === "review";

  return (
    <div className="flex flex-col gap-3">
      {reviewed ? null : (
        <>
          <Segmented
            label="How it sends"
            value={review ? "review" : "auto"}
            onChange={(mode) => onChange({ email_mode: mode })}
            options={[
              { value: "auto", label: "Sends on its own" },
              { value: "review", label: "I check it first" },
            ]}
            className="self-start"
          />
          <p className="-mt-1 text-xs text-fg-muted">
            {review
              ? "When it's due it waits on your My day: you read it, change anything, then send."
              : "Sent from your Gmail as plain text, in their business hours. An email with a blank field waits for you instead."}
          </p>
        </>
      )}
      {afterEmail ? (
        <label className="flex items-center justify-between gap-3 text-sm text-fg">
          <span>
            Reply in the same thread
            <span className="block text-xs text-fg-muted">{threaded ? `Goes as “Re: ${threadSubject || "the first email"}”.` : "Starts a new thread with its own subject."}</span>
          </span>
          <Switch label="Reply in the same thread" checked={threaded} onChange={(on) => onChange({ thread_reply: on })} />
        </label>
      ) : null}
      {threaded ? null : (
        <Field label="Subject">
          <Input {...bind("subject")} value={step.subject ?? ""} onChange={(event) => onChange({ subject: event.target.value })} placeholder="{{company}} and onboarding timelines" />
        </Field>
      )}
      <Field label="Email" hint={zippy ? "Optional with Zippy on: Zippy writes a fresh draft for each person, and this is only its starting point." : undefined}>
        <Textarea {...bind("body")} rows={9} value={step.body ?? ""} onChange={(event) => onChange({ body: event.target.value })} placeholder={"Hi {{first_name}},\n\n…\n\n{{sender_first_name}}"} />
      </Field>
      <MergeChips onInsert={insert} />
      {reviewed ? null : (
      <div className="rounded-md border border-line px-3 py-2.5">
        <label className="flex items-center justify-between gap-3">
          <span className="text-sm text-fg">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Sparkles aria-hidden className="size-3.5 text-brand-strong" /> Zippy writes it for each person
            </span>
            <span className="block text-xs text-fg-muted">
              A personal draft for each person from your notes, their account and the team&apos;s knowledge. You check every one before it sends; drafting
              costs about $0.002 an email, only when you click Draft.
            </span>
          </span>
          <Switch label="Zippy writes it for each person" checked={zippy} onChange={(on) => onChange({ ai_instructions: on ? "" : null })} />
        </label>
        {zippy ? (
          <Field label="What should Zippy say?" className="mt-3">
            <Textarea
              rows={4}
              value={step.ai_instructions ?? ""}
              onChange={(event) => onChange({ ai_instructions: event.target.value })}
              placeholder="Mention what changed at their company lately; under 90 words; ask for 20 minutes next week."
            />
          </Field>
        ) : null}
      </div>
      )}
    </div>
  );
}

/** A second version of the email, sent to half the people; Results shows which gets more replies. */
export function VariantFields({ step, threaded, onChange }: { step: DraftStep; threaded: boolean; onChange: (patch: Partial<DraftStep>) => void }) {
  const variant = step.variant_b ?? null;
  const set = (patch: { subject?: string; body?: string }) => onChange({ variant_b: { ...(variant ?? {}), ...patch } });
  const { bind, insert } = useFieldInsert({
    ...(threaded ? {} : { subject: { value: variant?.subject ?? "", set: (subject: string) => set({ subject }) } }),
    body: { value: variant?.body ?? "", set: (body: string) => set({ body }) },
  });
  return (
    <div className="flex flex-col gap-3">
      <label className="flex items-center justify-between gap-3 text-sm text-fg">
        <span>
          Test a second version
          <span className="block text-xs text-fg-muted">Half the people get version B. Results shows the replies to each.</span>
        </span>
        <Switch
          label="Test a second version"
          checked={variant !== null}
          onChange={(on) => onChange({ variant_b: on ? { subject: step.subject ?? "", body: step.body ?? "" } : null })}
        />
      </label>
      {variant ? (
        <>
          {threaded ? null : (
            <Field label="Version B subject">
              <Input {...bind("subject")} value={variant.subject ?? ""} onChange={(event) => set({ subject: event.target.value })} />
            </Field>
          )}
          <Field label="Version B email">
            <Textarea {...bind("body")} rows={7} value={variant.body ?? ""} onChange={(event) => set({ body: event.target.value })} />
          </Field>
          <MergeChips onInsert={insert} />
        </>
      ) : null}
    </div>
  );
}
