import { TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { useGetOutreachInboxes } from "@/shared/api/generated/outreach/outreach";
import { nudgeFor } from "../mailboxHealth";
import { cannotSend } from "./cannotSend";

function Line({ text, to, action }: { text: string; to: string; action: string }) {
  return (
    <p role="status" className="flex min-w-0 items-center gap-2 text-xs text-fg-muted">
      <TriangleAlert aria-hidden className="size-3.5 shrink-0 text-warning" />
      <span className="min-w-0 md:truncate">{text}</span>
      <Link to={to} className="shrink-0 text-accent hover:underline">
        {action} →
      </Link>
    </p>
  );
}

/** At most one line: the worst thing wrong with this person's email. Connecting for the first time is the setup steps' job. */
export function HeaderAlert({ meId }: { meId: string | undefined }) {
  const inboxes = useGetOutreachInboxes({ query: { staleTime: 5 * 60_000 } });
  const mailboxes = useGetMyMailboxes({ query: { staleTime: 5 * 60_000 } });
  if (cannotSend(inboxes.data, meId)) return <Line text="Your outreach inboxes can't send today, so campaign emails wait." to="/settings/inboxes" action="Fix it" />;
  const nudge = nudgeFor(mailboxes.data);
  return nudge && mailboxes.data?.state !== "none" ? <Line text={nudge.title} to="/settings/email" action={nudge.action} /> : null;
}
