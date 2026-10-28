import { MailWarning } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { Button } from "@/shared/ui";
import { nudgeFor } from "./mailboxHealth";

/** On my own day: a prompt to connect (or reconnect) the mailbox my email is logged from. */
export function MailboxNudge() {
  const mine = useGetMyMailboxes({ query: { staleTime: 5 * 60_000 } });
  const nudge = nudgeFor(mine.data);
  if (!nudge) return null;
  return (
    <div role="status" className="flex flex-wrap items-start gap-3 rounded-lg border border-warning bg-warning-soft p-3 text-sm">
      <MailWarning aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
      <div className="min-w-0 flex-1 basis-64">
        <p className="font-medium text-fg">{nudge.title}</p>
        <p className="mt-0.5 text-fg-muted">{nudge.text}</p>
      </div>
      <Button asChild size="sm" variant="primary">
        <Link to="/settings/email">{nudge.action}</Link>
      </Button>
    </div>
  );
}
