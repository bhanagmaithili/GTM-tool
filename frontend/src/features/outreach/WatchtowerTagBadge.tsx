import { Badge } from "@/shared/ui";

import { tagOf, tagWords } from "./linkedinProgress";

const TONE = { confirmed: "success", waiting: "warning", rep_word: "neutral", rep_marked: "neutral" } as const;
const HELP = {
  confirmed: "Watchtower saw this sent on LinkedIn.",
  waiting: "Opened on LinkedIn. Watchtower has not confirmed it was sent yet.",
  rep_word: "Watchtower did not confirm this one; it counts as done because the rep said so.",
  rep_marked: "The rep marked this sent by hand. Watchtower did not confirm it.",
} as const;

/** The one Watchtower tag on a LinkedIn step, wherever the step shows. Nothing for other channels and for a step not yet opened. */
export function WatchtowerTagBadge({ item, now }: { item: object; now?: Date }) {
  const tag = tagOf(item);
  const words = tagWords(item, now);
  if (!tag || !words) return null;
  return (
    <span title={tag.why ?? HELP[tag.state]}>
      <Badge tone={TONE[tag.state]}>{words}</Badge>
    </span>
  );
}
