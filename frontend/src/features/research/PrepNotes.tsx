import { Copy, NotebookPen } from "lucide-react";
import { useState } from "react";

import { Markdown } from "@/features/zippy/Markdown";
import type { PrepContext, PrepNotes as Notes } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Textarea, Tooltip, toast } from "@/shared/ui";

interface Props {
  notes: Notes | null | undefined;
  save: (text: string) => Promise<unknown>;
  remove: () => Promise<unknown>;
  /** What our prep would read, written as a prompt for the rep's own AI. */
  context: () => Promise<PrepContext>;
  canEdit: boolean;
  now?: Date;
}

const failed = (error: unknown, fallback: string) => toast.error(isApiError(error) ? error.message : fallback);

/** A rep's own prep notes, beside our prep: whatever they gathered elsewhere, pasted in. "Copy context" hands them what we
 * know as a prompt for their own AI. Nothing here costs AI; the notes show with who added them and aren't checked. */
export function PrepNotes({ notes, save, remove, context, canEdit, now = new Date() }: Props) {
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState<"saving" | "copying" | "removing" | null>(null);
  // When the browser won't let us write to the clipboard, the context shows in a box to copy by hand.
  const [manual, setManual] = useState<string | null>(null);

  const copy = async () => {
    setBusy("copying");
    try {
      const { text } = await context();
      try {
        await navigator.clipboard.writeText(text);
        setManual(null);
        toast.success("Context copied", { description: "Paste it into your own AI, then paste what it writes back here." });
      } catch {
        setManual(text);
        toast.error("The browser blocked copying", { description: "Select the text in the box and copy it." });
      }
    } catch (error) {
      failed(error, "Couldn't get the context");
    } finally {
      setBusy(null);
    }
  };
  const submit = async () => {
    if (!draft?.trim()) return;
    setBusy("saving");
    try {
      await save(draft);
      setDraft(null);
    } catch (error) {
      failed(error, "Couldn't save your notes");
    } finally {
      setBusy(null);
    }
  };
  const drop = async () => {
    setBusy("removing");
    try {
      await remove();
    } catch (error) {
      failed(error, "Couldn't remove the notes");
    } finally {
      setBusy(null);
    }
  };

  if (draft !== null) {
    return (
      <div className="flex flex-col gap-2 rounded-lg border border-line px-3 py-2.5">
        <p className="text-xs text-fg-muted">
          Paste what you gathered: from your own AI, your own digging or a colleague. The team sees it with your name; nobody checks it.
        </p>
        <Textarea
          aria-label="Your prep notes"
          autoFocus
          rows={8}
          maxLength={20000}
          value={draft}
          placeholder="Paste your notes here"
          onChange={(event) => setDraft(event.target.value)}
        />
        {manual ? (
          <Textarea aria-label="Context to copy" readOnly rows={5} value={manual} className="text-xs text-fg-muted" onFocus={(event) => event.target.select()} />
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Tooltip content="Copies what we know (their record, the account's research, every earlier touch, Beacon's knowledge) as a prompt for your own AI. Costs nothing.">
            <Button size="sm" variant="ghost" loading={busy === "copying"} onClick={() => void copy()}>
              <Copy /> Copy context for your AI
            </Button>
          </Tooltip>
          <span className="ml-auto" />
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setDraft(null);
              setManual(null);
            }}
          >
            Cancel
          </Button>
          <Button size="sm" loading={busy === "saving"} disabled={!draft.trim()} onClick={() => void submit()}>
            Save notes
          </Button>
        </div>
      </div>
    );
  }

  if (notes) {
    return (
      <section aria-label="Your prep notes" className="flex flex-col gap-1.5 rounded-lg border border-line px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <NotebookPen aria-hidden className="size-3.5 text-fg-muted" />
          <span className="text-xs font-medium text-fg">Prep notes</span>
          <span className="text-xs text-fg-subtle">
            Pasted by {notes.by?.name ?? "a teammate"} {formatRelative(notes.at, now)} · not checked
          </span>
          {canEdit ? (
            <span className="ml-auto flex items-center gap-3 text-xs">
              <button type="button" className="font-medium text-accent hover:underline" onClick={() => setDraft(notes.text)}>
                Edit
              </button>
              <button type="button" className="text-fg-muted hover:text-fg" disabled={busy === "removing"} onClick={() => void drop()}>
                Remove
              </button>
            </span>
          ) : null}
        </div>
        <div className="max-h-72 overflow-y-auto">
          <Markdown text={notes.text} />
        </div>
      </section>
    );
  }

  return canEdit ? (
    <button type="button" className="inline-flex items-center gap-1.5 self-start text-xs font-medium text-accent hover:underline" onClick={() => setDraft("")}>
      <NotebookPen aria-hidden className="size-3.5" /> Use my own notes
    </button>
  ) : null;
}
