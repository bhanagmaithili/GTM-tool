import type { ReactNode } from "react";

import type { MeetingDetail } from "@/shared/api/generated/model";
import { Block, SectionCards } from "./BriefSections";
import { sectionsOf } from "./briefText";
import { StakeholderFocus } from "./StakeholderFocus";
import { coverage, plan, stakeholders } from "./research";

/** What the older tools wrote, kept to read but folded away: none of it had the agents' context. */
export function Older({ title = "Older research", children }: { title?: string; children: ReactNode }) {
  return (
    <details className="rounded-lg border border-line px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium text-fg-muted">
        {title} <span className="font-normal text-fg-subtle">· From older tools, without the agents' context</span>
      </summary>
      <div className="mt-3 flex flex-col gap-6">{children}</div>
    </details>
  );
}

/** The old brief, web intel and demo story on a meeting that has them. */
export function OlderPrep({ meeting: m }: { meeting: MeetingDetail }) {
  const briefing = sectionsOf(typeof m.research?.executive_briefing === "string" ? m.research.executive_briefing : null, { fallback: "Overview" });
  const brief = sectionsOf(m.brief, { fallback: "Overview" });
  const story = sectionsOf(m.story, { fallback: "Strategy", numbered: true, limit: 6 });
  const people = stakeholders(m.research).length > 0 || coverage(m.research) !== null || plan(m.research).length > 0;
  if (!briefing.length && !brief.length && !story.length && !people) return null;
  return (
    <Older>
      {briefing.length ? (
        <Block title="Sales briefing">
          <SectionCards sections={briefing} />
        </Block>
      ) : null}
      {brief.length ? (
        <Block title="The brief">
          <SectionCards sections={brief} />
        </Block>
      ) : null}
      {story.length ? (
        <Block title="Demo story">
          <SectionCards sections={story} />
        </Block>
      ) : null}
      <StakeholderFocus research={m.research} />
    </Older>
  );
}
