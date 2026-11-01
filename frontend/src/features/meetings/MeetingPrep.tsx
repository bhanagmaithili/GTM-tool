import { Link } from "react-router-dom";

import { useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { AgentBrief } from "./AgentBrief";
import { Block } from "./BriefSections";
import { CallLevelCard } from "./CallLevelCard";
import { DealContext } from "./DealContext";
import { OutcomeTag } from "./MeetingBits";
import { MeetingPrepCard } from "./MeetingPrepCard";
import { OlderPrep } from "./OlderResearch";
import { Readiness } from "./Readiness";

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  canEdit: boolean;
  canIntel: boolean;
  now: Date;
  onLink: () => void;
  onAttendees: () => void;
}

/** Everything to walk in ready: the checklist, the Deal Assistant's brief, a fallback when there isn't one, the deal's gaps and the history. */
export function MeetingPrep({ meeting: m, options, canEdit, canIntel, now, onLink, onAttendees }: Props) {
  const cycle = useGetDealCycle(m.deal?.id ?? "", { query: { enabled: Boolean(m.deal) } });
  const briefed = Boolean(cycle.data?.brief || cycle.data?.highlights);
  return (
    <div className="flex flex-col gap-6 py-5">
      {!m.internal ? <Readiness meeting={m} canEdit={canEdit} onLink={onLink} onAttendees={onAttendees} /> : null}
      {!m.internal ? <AgentBrief meeting={m} view={cycle.data} loading={cycle.isLoading} failed={Boolean(cycle.error)} canEdit={canEdit} onLink={onLink} /> : null}
      {!m.internal ? <MeetingPrepCard meetingId={m.id} canPrepare={canIntel} briefed={briefed} /> : null}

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

      <OlderPrep meeting={m} />
    </div>
  );
}
