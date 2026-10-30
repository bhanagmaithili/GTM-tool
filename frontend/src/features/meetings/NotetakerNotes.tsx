import { ChevronDown, Copy, ExternalLink, NotebookPen } from "lucide-react";
import { useState } from "react";

import type { NotetakerNote } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, toast } from "@/shared/ui";
import { Block } from "./BriefSections";

const PREVIEW = 600;

function Note({ note, canUse, onUse }: { note: NotetakerNote; canUse: boolean; onUse: (text: string) => void }) {
  const [open, setOpen] = useState(note.text.length <= PREVIEW);
  const when = new Date(note.received_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  return (
    <article className="rounded-lg border border-line p-3 text-sm">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="inline-flex items-center gap-1.5 font-medium text-fg">
          <NotebookPen aria-hidden className="size-3.5 text-fg-muted" /> {note.provider_label}
        </span>
        <span className="text-xs text-fg-muted">
          {when}
          {note.mailbox ? ` · from ${note.mailbox.name}'s mailbox` : ""}
        </span>
        <div className="ml-auto flex items-center gap-1">
          {note.doc_url ? (
            <Button asChild size="sm" variant="ghost">
              <a href={note.doc_url} target="_blank" rel="noreferrer">
                <ExternalLink /> Open the doc
              </a>
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={() => void navigator.clipboard.writeText(note.text).then(() => toast.success("Notes copied"))}>
            <Copy /> Copy
          </Button>
          {canUse ? (
            <Button size="sm" variant="ghost" onClick={() => onUse(note.text)}>
              Use as my notes
            </Button>
          ) : null}
        </div>
      </div>
      {note.subject ? <p className="mb-1 text-xs text-fg-muted">{note.subject}</p> : null}
      <p className={cn("whitespace-pre-line text-fg", !open && "line-clamp-6")}>{note.text}</p>
      {note.text.length > PREVIEW ? (
        <button type="button" onClick={() => setOpen(!open)} className="mt-1 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg">
          <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} /> {open ? "Show less" : "Show all"}
        </button>
      ) : null}
    </article>
  );
}

/** What the notetakers people already use (Granola, Gemini, Otter, Fathom…) emailed after the call, kept as they wrote it. */
export function NotetakerNotes({ notes, canUse, onUse }: { notes: NotetakerNote[]; canUse: boolean; onUse: (text: string) => void }) {
  if (!notes.length) return null;
  return (
    <Block title="From the notetaker" hint="Brought in from the team's mailboxes">
      <div className="flex flex-col gap-2.5">
        {notes.map((note) => (
          <Note key={note.id} note={note} canUse={canUse} onUse={onUse} />
        ))}
      </div>
    </Block>
  );
}
