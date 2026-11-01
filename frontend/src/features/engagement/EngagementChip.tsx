import type { EngagementBrief, EngagementTouch } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Tag, Tooltip } from "@/shared/ui";
import { stateTone, touchLine } from "./states";

function Side({ who, touch, none, now }: { who: string; touch: EngagementTouch | null; none: string; now: Date }) {
  return (
    <span className="flex flex-col">
      <span>
        <span className="font-medium">{who}:</span> {touch ? touchLine(touch, now) : none}
      </span>
      {touch?.detail ? <span className="line-clamp-2 text-ink-fg/75">{touch.detail}</span> : null}
    </span>
  );
}

/** Where we stand with this buyer, as one chip: the state, with what to do, why and both sides' latest touch on hover. */
export function EngagementChip({ engagement, now }: { engagement: EngagementBrief | null | undefined; now: Date }) {
  if (!engagement) return null;
  const tone = stateTone(engagement.state);
  const tip = (
    <span className="flex max-w-80 flex-col gap-1.5">
      <span className="font-medium">{tone.action}</span>
      <span>{engagement.reason}</span>
      <Side who="Us" touch={engagement.last_rep} none="nothing yet" now={now} />
      <Side who="Them" touch={engagement.last_client} none="nothing yet" now={now} />
      {engagement.next_meeting ? (
        <span>
          <span className="font-medium">Next:</span> {engagement.next_meeting.title}, {formatDateTime(engagement.next_meeting.at)}
        </span>
      ) : null}
    </span>
  );
  return (
    <Tooltip content={tip}>
      <span>
        <Tag color={tone.color} dot>
          {engagement.label}
        </Tag>
      </span>
    </Tooltip>
  );
}
