import { useState } from "react";

import { formatDateTime } from "@/shared/lib/format";
import { Button, Textarea, toast } from "@/shared/ui";
import type { Guideline } from "./guidelinesApi";

interface Props {
  title: string;
  help: string;
  guideline: Guideline;
  save: (text: string) => Promise<unknown>;
  saving: boolean;
  /** Who edits it, said to everyone who can only read it. */
  editors: string;
}

/** One writing-guidelines box: plain text, who last edited it and when, and a Save for the people allowed to edit. Everyone else reads it. */
export function GuidelineBox({ title, help, guideline, save, saving, editors }: Props) {
  const [text, setText] = useState(guideline.text);
  const dirty = text.trim() !== guideline.text.trim();
  const submit = async () => {
    try {
      await save(text);
      toast.success("Saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-line-subtle bg-surface p-4" aria-label={title}>
      <p className="text-sm font-medium">{title}</p>
      <p className="text-sm text-fg-muted">{help}</p>
      <Textarea aria-label={title} rows={6} maxLength={guideline.max_chars} value={text} readOnly={!guideline.can_edit} placeholder={guideline.can_edit ? "Nothing written yet." : "Nothing written yet. Its owner writes it."} onChange={(event) => setText(event.target.value)} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-fg-muted">{guideline.edited_by && guideline.edited_at ? `Last edited by ${guideline.edited_by}, ${formatDateTime(guideline.edited_at)}` : "Not edited yet"}</p>
        {guideline.can_edit ? (
          <Button size="sm" variant="primary" disabled={!dirty} loading={saving} onClick={() => void submit()}>
            Save
          </Button>
        ) : (
          <p className="text-xs text-fg-muted">You can read this. {editors} edits it.</p>
        )}
      </div>
    </section>
  );
}
