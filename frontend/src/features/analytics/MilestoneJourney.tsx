import { Route } from "lucide-react";

import type { DashboardSummary, Milestone } from "@/shared/api/legacyDashboard";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Tooltip } from "@/shared/ui";
import { compactMoney, delta } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { deals, MILESTONE_INFO, PHASES } from "./labels";

interface Props {
  summary: DashboardSummary;
  /** "the 7 days before", for the comparison hints. */
  previousName: string;
  onOpen: (milestone: Milestone) => void;
}

/** Every stage a deal reached for the first time in the period, phase by phase, against the period before. */
export function MilestoneJourney({ summary, previousName, onOpen }: Props) {
  const count = (m: Milestone) => summary[`${m}_count`];
  const previous = (m: Milestone) => summary[`prev_${m}_count`];
  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <Tooltip content="Each company counts once per stage: the first time its deal reaches it. Only live deals in the sales pipeline count.">
            <span className="inline-flex items-center gap-2">
              <Route aria-hidden className="size-4 text-fg-muted" /> Stage milestones
            </span>
          </Tooltip>
        }
        actions={previousName ? <span className="text-xs text-fg-subtle">vs {previousName}</span> : null}
      />
      <CardBody className="grid gap-4 lg:grid-cols-3">
        {PHASES.map((phase) => (
          <section key={phase.title} className="flex flex-col gap-2">
            <h3 className="text-xs font-medium tracking-wide text-fg-muted uppercase">{phase.title}</h3>
            <div className="grid grid-cols-3 gap-2 lg:grid-cols-1 xl:grid-cols-3">
              {phase.milestones.map((m) => {
                const won = m === "closed_won";
                const value = won && summary.closed_won_value ? compactMoney(summary.closed_won_value) : formatNumber(count(m));
                return (
                  <StatTile
                    key={m}
                    label={MILESTONE_INFO[m].label}
                    value={value}
                    hint={MILESTONE_INFO[m].hint}
                    delta={delta(count(m), previous(m))}
                    previous={previousName ? `${formatNumber(previous(m))} in ${previousName}` : undefined}
                    detail={won && summary.closed_won_value ? deals(count(m)) : count(m) ? "View deals" : undefined}
                    tone={won && count(m) ? "good" : "default"}
                    onOpen={count(m) ? () => onOpen(m) : undefined}
                  />
                );
              })}
            </div>
          </section>
        ))}
      </CardBody>
    </Card>
  );
}
