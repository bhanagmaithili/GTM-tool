import { clockTime } from "./goesOut";
import { hintDue, progressOf, tagOf } from "./linkedinProgress";
import { LoopLine } from "./loop/LoopLine";
import { loopOf } from "./loop/loopHops";
import { WatchtowerTagBadge } from "./WatchtowerTagBadge";

interface Props {
  item: object;
  now: Date;
}

/** The one Watchtower tag for a LinkedIn step, with when it was opened and what to do while it waits; nothing for a step that hasn't been opened. */
export function LinkedInProgressLine({ item, now }: Props) {
  const tag = tagOf(item);
  if (!tag && !loopOf(item)) return null;
  const { linkedin_clicked_at: clicked, linkedin_running: running } = progressOf(item);
  const waiting = tag?.state === "waiting";
  return (
    <div role="status" className="flex flex-col gap-0.5 text-sm">
      <p className="flex flex-wrap items-center gap-1.5">
        <WatchtowerTagBadge item={item} now={now} />
        {waiting && clicked ? <span className="text-xs text-fg-muted">opened {clockTime(clicked, now)}</span> : null}
      </p>
      <LoopLine item={item} />
      {/* Watchtower isn't running, so nothing will report it: Mark sent is the way. Running, and a few minutes on: it probably isn't sent yet. */}
      {waiting && running === false ? <p className="text-xs text-fg-muted">Watchtower isn&apos;t running: press Mark sent.</p> : null}
      {waiting && running && hintDue(item, now) ? <p className="text-xs text-fg-muted">Open the profile on LinkedIn (Watchtower watches the page), or press Mark sent.</p> : null}
    </div>
  );
}
