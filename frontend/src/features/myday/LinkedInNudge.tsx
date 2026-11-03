import { Linkedin } from "lucide-react";

import { WatchtowerUpdateSteps } from "@/features/reach/WatchtowerUpdate";
import { useGetMyLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { Button } from "@/shared/ui";

/** On my own day: their Watchtower needs updating, or approved LinkedIn steps are waiting and it hasn't checked in during the last hour. */
export function LinkedInNudge() {
  const mine = useGetMyLinkedinSend({ query: { staleTime: 5 * 60_000 } });
  if (mine.data?.update_required) {
    return (
      <div role="status" data-tour="watchtower-update" className="flex flex-col gap-2 rounded-lg border border-warning bg-warning-soft p-3 text-sm">
        <p className="flex items-center gap-2 font-medium text-fg">
          <Linkedin aria-hidden className="size-4 shrink-0 text-fg-muted" />
          Update Watchtower to {mine.data.min_version}
        </p>
        <WatchtowerUpdateSteps mine={mine.data} />
      </div>
    );
  }
  if (!mine.data?.open_linkedin) return null;
  const count = mine.data.approved;
  return (
    <div role="status" data-tour="linkedin-nudge" className="flex flex-wrap items-start gap-3 rounded-lg border border-line bg-surface-overlay p-3 text-sm">
      <Linkedin aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-muted" />
      <div className="min-w-0 flex-1 basis-64">
        <p className="font-medium text-fg">
          Open LinkedIn to send {count} approved {count === 1 ? "step" : "steps"}
        </p>
        <p className="mt-0.5 text-fg-muted">Watchtower sends them while your LinkedIn tab is open and "Send approved LinkedIn steps" is on.</p>
      </div>
      <Button asChild size="sm">
        <a href="https://www.linkedin.com/feed/" target="_blank" rel="noreferrer">
          Open LinkedIn
        </a>
      </Button>
    </div>
  );
}
