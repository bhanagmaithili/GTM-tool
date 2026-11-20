import { Link } from "react-router-dom";

/** A piece with no text yet: the server says what it waits for (`note`, the Sequences page's own resolver); nothing is worded here. The link opens the My day task where the theme is chosen; with no such task there is no link. */
export function EmptyDraft({ taskId, note }: { taskId?: string | null; note?: string | null }) {
  return (
    <p role="status" className="rounded-md border border-line bg-surface-raised px-3 py-2 text-sm text-fg-muted">
      {note || "No draft yet."}
      {taskId ? (
        <>
          {" "}
          <Link className="text-brand underline" to={`/marketing/my-day?task=${taskId}`}>
            Open the task
          </Link>
        </>
      ) : null}
    </p>
  );
}
