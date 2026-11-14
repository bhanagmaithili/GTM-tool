import { useQueryClient } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { useState } from "react";

import type { ItemView, SessionView } from "@/shared/api/generated/model";
import {
  useDecideItem,
  useGetReviewNotes,
  useStartReview,
} from "@/shared/api/generated/sales-review/sales-review";
import { formatDay } from "@/shared/lib/format";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  Select,
  Skeleton,
} from "@/shared/ui";

function Item({
  item,
  session,
  onChange,
}: {
  item: ItemView;
  session: SessionView;
  onChange: (item: ItemView) => void;
}) {
  const decide = useDecideItem();
  const [owner, setOwner] = useState(item.owner_user_id ?? "");
  const [text, setText] = useState(item.text);
  const settle = (status: "approved" | "denied") =>
    decide.mutate(
      { itemId: item.id, data: { status, owner_user_id: owner || null, text } },
      { onSuccess: onChange },
    );
  const open = item.status === "suggested";
  return (
    <li className="space-y-2 py-3 text-sm">
      {open ? (
        <>
          <textarea
            aria-label="Action"
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={2}
            className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-fg"
          />
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="For"
              value={owner}
              onChange={(event) => setOwner(event.target.value)}
              className="h-8 w-48"
            >
              <option value="">
                {item.owner_name ? `${item.owner_name}? pick who` : "Pick who"}
              </option>
              {session.people.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
            <Button
              size="sm"
              disabled={!owner || decide.isPending}
              onClick={() => settle("approved")}
            >
              Approve
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={decide.isPending}
              onClick={() => settle("denied")}
            >
              Deny
            </Button>
          </div>
          {decide.isError ? (
            <p className="text-xs text-danger">
              Couldn't save that one. Try again.
            </p>
          ) : null}
        </>
      ) : (
        <p className="flex flex-wrap items-center gap-2 text-fg">
          <Badge tone={item.status === "denied" ? "neutral" : "success"}>
            {item.status}
          </Badge>
          {session.people.find((person) => person.id === item.owner_user_id)
            ?.name ?? item.owner_name}
          : {item.text}
        </p>
      )}
    </li>
  );
}

/** Show review meeting summary: pick the review call's notes (or paste them), then approve or deny each suggested action. */
export function ReviewActions() {
  const [open, setOpen] = useState(false);
  const [pasted, setPasted] = useState("");
  const [session, setSession] = useState<SessionView | null>(null);
  const notes = useGetReviewNotes({ query: { enabled: open } });
  const start = useStartReview();
  const queryClient = useQueryClient();
  const begin = (data: { note_id?: string; pasted?: string; title?: string }) =>
    start.mutate({ data }, { onSuccess: setSession });
  const change = (item: ItemView) =>
    setSession((current) =>
      current
        ? {
            ...current,
            items: current.items.map((candidate) =>
              candidate.id === item.id ? item : candidate,
            ),
          }
        : current,
    );
  const close = () => {
    setOpen(false);
    setSession(null);
    setPasted("");
    void queryClient.invalidateQueries({
      queryKey: ["/api/v2/sales-review/notes/recent"],
    });
  };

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
            <div className="space-y-2">
              <p className="text-sm font-medium text-fg">
                {session.title} · {formatDay(session.taken_on)}
              </p>
              {session.items.length ? (
                <ul className="divide-y divide-line-subtle">
                  {session.items.map((item) => (
                    <Item
                      key={item.id}
                      item={item}
                      session={session}
                      onChange={change}
                    />
                  ))}
                </ul>
              ) : (
                <EmptyState
                  title="No next steps found"
                  description="These notes have no Suggested next steps section. Paste them with it, or pick another call."
                />
              )}
            </div>
          ) : (
            <div className="space-y-4">
              {notes.isLoading ? (
                <Skeleton className="h-32" />
              ) : (
                <ul className="divide-y divide-line-subtle">
                  {(notes.data ?? []).map((note) => (
                    <li
                      key={note.id}
                      className={note.client ? "opacity-60" : undefined}
                    >
                      <button
                        type="button"
                        className="flex w-full items-center justify-between gap-2 py-2 text-left text-sm hover:underline"
                        onClick={() => begin({ note_id: note.id })}
                      >
                        <span>
                          {note.title}{" "}
                          <span className="text-xs text-fg-muted">
                            · {formatDay(note.received_at.slice(0, 10))} ·{" "}
                            {note.provider}
                          </span>
                        </span>
                        <span className="flex gap-1">
                          {note.reviewed ? (
                            <Badge tone="neutral">taken</Badge>
                          ) : null}
                          {note.client ? (
                            <Badge tone="neutral">client joined</Badge>
                          ) : null}
                        </span>
                      </button>
                    </li>
                  ))}
                  {!notes.data?.length ? (
                    <li className="py-2 text-sm text-fg-muted">
                      No notes from the last two weeks.
                    </li>
                  ) : null}
                </ul>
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
