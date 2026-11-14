import { useQueryClient } from "@tanstack/react-query";
import { ListChecks, Plus } from "lucide-react";
import { useState } from "react";

import type { NoteChoice, SessionView } from "@/shared/api/generated/model";
import {
  useGetReviewNotes,
  useStartReview,
} from "@/shared/api/generated/sales-review/sales-review";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Dialog, Skeleton } from "@/shared/ui";
import { SessionBody } from "./ReviewSession";

const SECTIONS: { group: NoteChoice["group"]; title: string }[] = [
  { group: "usual", title: "Likely your review · your usual call" },
  { group: "likely", title: "Likely your review" },
  { group: "other", title: "Other meetings you were in" },
];

function NoteRow({
  note,
  onPick,
}: {
  note: NoteChoice;
  onPick: (id: string) => void;
}) {
  return (
    <li className={note.client ? "opacity-60" : undefined}>
      <button
        type="button"
        className="flex w-full items-center justify-between gap-2 py-2 text-left text-sm hover:underline"
        onClick={() => onPick(note.id)}
      >
        <span>
          {note.title}{" "}
          <span className="text-xs text-fg-muted">
            · {formatDay(note.received_at.slice(0, 10))} · {note.provider}
          </span>
        </span>
        <span className="flex gap-1">
          {note.reviewed ? <Badge tone="neutral">taken</Badge> : null}
          {note.client ? <Badge tone="neutral">client joined</Badge> : null}
        </span>
      </button>
    </li>
  );
}

/** Show review meeting summary: pick the review call's notes (or paste them), then approve or deny each suggested action, or add your own. */
export function ReviewActions() {
  const [open, setOpen] = useState(false);
  const [pasted, setPasted] = useState("");
  const [session, setSession] = useState<SessionView | null>(null);
  const notes = useGetReviewNotes({ query: { enabled: open } });
  const start = useStartReview();
  const queryClient = useQueryClient();
  const begin = (data: {
    note_id?: string;
    pasted?: string;
    title?: string;
    blank?: boolean;
  }) => start.mutate({ data }, { onSuccess: setSession });
  const close = () => {
    setOpen(false);
    setSession(null);
    setPasted("");
    void queryClient.invalidateQueries({
      queryKey: ["/api/v2/sales-review/notes/recent"],
    });
  };
  const choices = notes.data ?? [];
  const unsure = choices.filter((note) => note.group === "unsure");

  return (
    <>
      <Button
        data-tour="review-actions-button"
        size="sm"
        variant="secondary"
        onClick={() => setOpen(true)}
      >
        <ListChecks /> Show review meeting summary
      </Button>
      <Button
        data-tour="review-add-item-button"
        size="sm"
        variant="secondary"
        onClick={() => {
          setOpen(true);
          begin({ blank: true });
        }}
      >
        <Plus /> Add action item
      </Button>
      {open ? (
        <Dialog
          open
          side="right"
          className="w-[min(40rem,100vw)]"
          onOpenChange={(next) => !next && close()}
          title="Review meeting summary"
          description="Suggestions only you can see. Approving makes a task on that person's My Day."
        >
          {session ? (
            <SessionBody session={session} onChange={setSession} />
          ) : (
            <div className="space-y-4">
              {notes.isLoading ? (
                <Skeleton className="h-32" />
              ) : (
                <>
                  {SECTIONS.map(({ group, title }) => {
                    const rows = choices.filter((note) => note.group === group);
                    return rows.length ? (
                      <section key={group} aria-label={title}>
                        <h3 className="text-xs font-medium text-fg-muted">
                          {title}
                        </h3>
                        <ul className="divide-y divide-line-subtle">
                          {rows.map((note) => (
                            <NoteRow
                              key={note.id}
                              note={note}
                              onPick={(id) => begin({ note_id: id })}
                            />
                          ))}
                        </ul>
                      </section>
                    ) : null;
                  })}
                  {unsure.length ? (
                    <details>
                      <summary className="cursor-pointer text-xs font-medium text-fg-muted">
                        Not sure whose ({unsure.length})
                      </summary>
                      <ul className="divide-y divide-line-subtle">
                        {unsure.map((note) => (
                          <NoteRow
                            key={note.id}
                            note={note}
                            onPick={(id) => begin({ note_id: id })}
                          />
                        ))}
                      </ul>
                    </details>
                  ) : null}
                  {!choices.length ? (
                    <p className="py-2 text-sm text-fg-muted">
                      No notes from the last two weeks of meetings you were in.
                    </p>
                  ) : null}
                </>
              )}
              <div className="space-y-2">
                <label
                  className="text-sm font-medium text-fg"
                  htmlFor="review-paste"
                >
                  Or paste the notes
                </label>
                <textarea
                  id="review-paste"
                  value={pasted}
                  onChange={(event) => setPasted(event.target.value)}
                  rows={6}
                  className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-fg"
                />
                <Button
                  size="sm"
                  disabled={!pasted.trim() || start.isPending}
                  onClick={() => begin({ pasted, title: "Review meeting" })}
                >
                  Read action items
                </Button>
              </div>
              {start.isError ? (
                <p className="text-xs text-danger">
                  Couldn't read those notes.
                </p>
              ) : null}
            </div>
          )}
        </Dialog>
      ) : null}
    </>
  );
}
