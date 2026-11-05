import { CheckCircle2, Loader2 } from "lucide-react";

import { useGetMyLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { clockTime } from "./goesOut";
import { hintDue, progressOf } from "./linkedinProgress";

interface Props {
  item: object;
  now: Date;
}

/** "Waiting for LinkedIn" from the click, "Confirmed" the moment Watchtower sees it sent; nothing for a step that hasn't been opened. */
export function LinkedInProgressLine({ item, now }: Props) {
  const { linkedin_state: state, linkedin_clicked_at: clicked, linkedin_confirmed_at: confirmed } = progressOf(item);
  if (state === "confirmed") {
    return (
      <p role="status" className="flex items-center gap-1.5 text-sm font-medium text-success">
        <CheckCircle2 aria-hidden className="size-4" /> Confirmed ✓{confirmed ? ` at ${clockTime(confirmed, now)}` : ""}
      </p>
    );
  }
  if (state !== "waiting_for_linkedin") return null;
  return (
    <div role="status" className="flex flex-col gap-0.5 text-sm">
      <p className="flex items-center gap-1.5 font-medium text-fg">
        <Loader2 aria-hidden className="size-4 animate-spin text-fg-muted" /> Waiting for LinkedIn{clicked ? ` · opened ${clockTime(clicked, now)}` : ""}
      </p>
      {hintDue(item, now) ? <NotSeenHint /> : null}
    </div>
  );
}

/** Only asked for once a step has waited a few minutes. Watchtower was seen lately, so one still unconfirmed probably isn't sent yet. */
function NotSeenHint() {
  const mine = useGetMyLinkedinSend({ query: { staleTime: 60_000 } });
  // open_linkedin: approved steps are waiting and it hasn't checked in during the last hour.
  const seen = Boolean(mine.data?.connected) && !mine.data?.open_linkedin;
  return seen ? <p className="text-xs text-fg-muted">Watchtower hasn&apos;t seen it yet: finish it on LinkedIn, or press Mark sent.</p> : null;
}
