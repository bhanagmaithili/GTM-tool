import { Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetMeetingPrep } from "@/shared/api/generated/meetings/meetings";
import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Button, EmptyState } from "@/shared/ui";
import { Block, SectionCards } from "./BriefSections";
import { sectionsOf } from "./briefText";
import { CallLevelCard } from "./CallLevelCard";
import { DealContext } from "./DealContext";
import { OutcomeTag } from "./MeetingBits";
import { MeetingPrepCard } from "./MeetingPrepCard";
import { Readiness } from "./Readiness";
import { StakeholderFocus } from "./StakeholderFocus";
import type { MeetingAi } from "./useMeetingAi";

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  ai: MeetingAi;
  canEdit: boolean;
  canIntel: boolean;
  now: Date;
  onLink: () => void;
  onAttendees: () => void;
}

/** Everything to walk in ready: the checklist, the researched prep, the earlier brief, the audience, the deal's gaps, the history
 * and the story. */
export function MeetingPrep({ meeting: m, options, ai, canEdit, canIntel, now, onLink, onAttendees }: Props) {
  // Once the researched prep exists, the earlier AI write-ups it replaces step aside.
  const researched = Boolean(useGetMeetingPrep(m.id).data?.brief);
  const briefing = researched ? [] : sectionsOf(typeof m.research?.executive_briefing === "string" ? m.research.executive_briefing : null, { fallback: "Overview" });
  const brief = sectionsOf(m.brief, { fallback: "Overview" });
  const story = sectionsOf(m.story, { fallback: "Strategy", numbered: true, limit: 6 });
  const needsAccount = !m.account ? "Link the account first: the AI works from it." : undefined;
  return (
    <div className="flex flex-col gap-6 py-5">
      {!m.internal ? <Readiness meeting={m} ai={ai} canEdit={canEdit} canIntel={canIntel} onLink={onLink} onAttendees={onAttendees} /> : null}
      {!m.internal ? <MeetingPrepCard meetingId={m.id} canPrepare={canIntel} /> : null}

      {briefing.length ? (
        <Block title="Sales briefing" hint="From web intel">
          <SectionCards sections={briefing} />
        </Block>
      ) : null}

      {researched ? null : (
        <Block
          title="The brief"
          hint={m.prep.sent_at ? `Emailed to the rep ${formatDay(m.prep.sent_at)}` : undefined}
          action={
            canIntel && brief.length ? (
              <Button size="sm" variant="ghost" loading={ai.brief.isPending} disabled={!m.account} onClick={() => ai.brief.mutate()}>
                <Sparkles /> Rewrite
              </Button>
            ) : null
          }
        >
          {brief.length ? (
            <SectionCards sections={brief} />
          ) : (
            <EmptyState
              title="No brief yet"
              description={needsAccount ?? (canIntel ? "Write one from the account, the deal, the people and the history: about thirty seconds." : "An AE can write it, or it arrives by email before the meeting.")}
              action={
                canIntel && m.account ? (
                  <Button variant="primary" loading={ai.brief.isPending} onClick={() => ai.brief.mutate()}>
                    <Sparkles /> Write the brief
                  </Button>
                ) : null
              }
            />
          )}
        </Block>
      )}

      <Block title="Call level" hint="Sales SOP, stage 04">
        <CallLevelCard meeting={m} options={options} canEdit={canEdit} now={now} />
      </Block>

      {m.deal ? <DealContext dealId={m.deal.id} /> : null}

      {m.previous.length ? (
        <Block title={`Earlier meetings with ${m.account?.name ?? "them"}`}>
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {m.previous.map((p) => (
              <li key={p.id} className="flex flex-col gap-0.5 px-3 py-2 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-fg-muted tabular-nums">{p.scheduled_at ? formatDay(p.scheduled_at) : "No date"}</span>
                  <Link to={`/meetings/${p.id}`} className="font-medium text-fg hover:underline">
                    {p.title}
                  </Link>
                  <OutcomeTag status={p.status} outcomes={options?.outcomes} />
                </div>
                {p.summary ? <p className="line-clamp-2 text-fg-muted">{p.summary}</p> : null}
              </li>
            ))}
          </ul>
        </Block>
      ) : null}

      {researched ? null : (
        <Block
          title="Demo story"
          action={
            canIntel && story.length ? (
              <Button size="sm" variant="ghost" loading={ai.story.isPending} onClick={() => ai.story.mutate()}>
                <Sparkles /> Rewrite
              </Button>
            ) : null
          }
        >
          {story.length ? (
            <SectionCards sections={story} />
          ) : (
            <EmptyState
              title="No story yet"
              description={needsAccount ?? "An opening hook, the discovery question, the story lineup, how we're different, objections and the next step."}
              action={
                canIntel && m.account ? (
                  <Button loading={ai.story.isPending} onClick={() => ai.story.mutate()}>
                    <Sparkles /> Write the story
                  </Button>
                ) : null
              }
            />
          )}
        </Block>
      )}

      <StakeholderFocus research={m.research} />
    </div>
  );
}
