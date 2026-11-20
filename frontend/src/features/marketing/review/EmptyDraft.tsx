import { Link } from "react-router-dom";

/** A piece with no text yet: it waits for a theme. The link opens the My day task where the theme is chosen; with no such task there is no link. */
export function EmptyDraft({ taskId }: { taskId?: string | null }) {
  return (
    <p role="status" className="rounded-md border border-line bg-surface-raised px-3 py-2 text-sm text-fg-muted">
      No draft yet. Waiting for a theme.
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
