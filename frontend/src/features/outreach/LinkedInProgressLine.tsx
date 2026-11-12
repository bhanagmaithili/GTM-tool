import { CheckCircle2, Loader2 } from "lucide-react";

import { clockTime } from "./goesOut";
import { hintDue, progressOf } from "./linkedinProgress";

interface Props {
  item: object;
  now: Date;
}

/** "Waiting for Watchtower to confirm" from the click, "Confirmed" the moment Watchtower sees it sent; nothing for a step that hasn't been opened. */
export function LinkedInProgressLine({ item, now }: Props) {
  const { linkedin_state: state, linkedin_clicked_at: clicked, linkedin_confirmed_at: confirmed, linkedin_running: running } = progressOf(item);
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
        <Loader2 aria-hidden className="size-4 animate-spin text-fg-muted" /> Waiting for Watchtower to confirm{clicked ? ` · opened ${clockTime(clicked, now)}` : ""}
      </p>
      {/* Watchtower isn't running, so nothing will report it: Mark sent is the way. Running, and a few minutes on: it probably isn't sent yet. */}
      {running === false ? <p className="text-xs text-fg-muted">Watchtower isn&apos;t running: press Mark sent.</p> : null}
      {running && hintDue(item, now) ? <p className="text-xs text-fg-muted">Watchtower hasn&apos;t seen it yet: finish it on LinkedIn, or press Mark sent.</p> : null}
    </div>
  );
}
