import { Download, Linkedin } from "lucide-react";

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
  if (mine.data?.update_available && mine.data.download_url && !mine.data.open_linkedin) {
    // Theirs still sends: this only says a newer one is out (spec 42.4).
    return (
      <div role="status" data-tour="watchtower-newer" className="flex flex-wrap items-start gap-3 rounded-lg border border-line bg-surface-overlay p-3 text-sm">
        <Linkedin aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-muted" />
        <div className="min-w-0 flex-1 basis-64">
          <p className="font-medium text-fg">Watchtower {mine.data.latest_version} is out</p>
          <p className="mt-0.5 break-words text-fg-muted">{mine.data.whats_new ?? `You're on ${mine.data.version}.`} Replace your Watchtower folder's contents with it, then reload Watchtower in chrome://extensions.</p>
        </div>
        <Button asChild size="sm">
          <a href={mine.data.download_url} rel="noreferrer">
            <Download aria-hidden /> Download
          </a>
        </Button>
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
        <p className="mt-0.5 text-fg-muted">Send each one yourself (Open link), then press Mark sent. Watchtower, running in Chrome, checks that it went.</p>
      </div>
      <Button asChild size="sm">
        <a href="https://www.linkedin.com/feed/" target="_blank" rel="noreferrer">
          Open LinkedIn
        </a>
      </Button>
    </div>
  );
}
