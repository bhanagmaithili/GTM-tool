import { Layers } from "lucide-react";
import { useState } from "react";

import type { OwnerPipeline, StageAmount } from "@/shared/api/legacyDashboard";
import { money } from "@/shared/lib/money";
import { Segmented } from "@/shared/ui";
import { BarList } from "./charts/BarList";
import { ChartCard } from "./charts/ChartCard";
import { SERIES_COLORS } from "./charts/series";
import { compactMoney } from "./charts/delta";
import { StackedBars } from "./charts/StackedBars";
import { deals, stageLabel } from "./labels";
import { byPipelineOrder, type Phase } from "./stagePhases";

interface Props {
  byStage: StageAmount[];
  byOwner: OwnerPipeline[];
  order: string[];
  phases: Phase[];
  names: Record<string, string>;
  onStage: (stage: StageAmount) => void;
  onOwnerPhase: (owner: OwnerPipeline, phase: Phase) => void;
}

/** How the open pipeline is spread: down the stages, and across the AEs who hold it. */
export function PipelineShape({ byStage, byOwner, order, phases, names, onStage, onOwnerPhase }: Props) {
  const [view, setView] = useState<"stage" | "owner">("stage");
  const stages = byPipelineOrder(byStage, (stage) => stage.key, order);
  const series = phases.map((phase, index) => ({ key: phase.key, label: phase.label, color: SERIES_COLORS[index] }));
  const split = (owner: OwnerPipeline, phase: Phase) => {
    const parts = owner.stages.filter((stage) => phase.stages.includes(stage.key));
    return { amount: parts.reduce((sum, stage) => sum + stage.amount, 0), count: parts.reduce((sum, stage) => sum + stage.deal_count, 0) };
  };
  const ownerName = (owner: OwnerPipeline) => (owner.user_id ? owner.rep_name : "No AE");
  const groups = phases.map((phase) => `${phase.label}: ${phase.stages.map((stage) => names[stage] ?? stage).join(", ")}`).join(" · ");

  return (
    <ChartCard
      title="Where the pipeline sits"
      icon={<Layers aria-hidden className="size-4 text-fg-muted" />}
      hint={view === "stage" ? "Open pipeline in each stage, in pipeline order. Click a stage for its deals." : `Each AE's open pipeline by funnel group. ${groups}.`}
      actions={
        <Segmented
          label="Break down by"
          options={[
            { value: "stage", label: "By stage" },
            { value: "owner", label: "By AE" },
          ]}
          value={view}
          onChange={setView}
        />
      }
      table={
        view === "stage"
          ? {
              columns: ["Stage", "Amount", "Deals", "Weighted"],
              rows: stages.map((stage) => [stageLabel(stage.label), money(stage.amount), stage.deal_count, money(stage.weighted_amount)]),
            }
          : {
              columns: ["AE", ...phases.map((phase) => phase.label), "Total", "Deals"],
              rows: byOwner.map((owner) => [ownerName(owner), ...phases.map((phase) => money(split(owner, phase).amount)), money(owner.amount), owner.deal_count]),
            }
      }
    >
      {view === "stage" ? (
        <BarList
          emptyText="No open deals"
          rows={stages.map((stage) => ({
            key: stage.key,
            label: stageLabel(stage.label),
            value: stage.amount,
            display: compactMoney(stage.amount),
            secondary: deals(stage.deal_count),
            hint: `${money(stage.amount)} in ${deals(stage.deal_count)} · ${money(stage.weighted_amount)} weighted`,
            onOpen: () => onStage(stage),
          }))}
        />
      ) : (
        <StackedBars
          series={series}
          emptyText="No open deals"
          rows={byOwner.map((owner) => ({
            key: owner.key,
            label: ownerName(owner),
            total: owner.amount,
            totalDisplay: compactMoney(owner.amount),
            secondary: deals(owner.deal_count),
            segments: phases.map((phase) => {
              const { amount, count } = split(owner, phase);
              return {
                key: phase.key,
                value: amount,
                hint: `${ownerName(owner)} · ${phase.label}: ${compactMoney(amount)} in ${deals(count)}`,
                onOpen: owner.user_id && amount ? () => onOwnerPhase(owner, phase) : undefined,
              };
            }),
          }))}
        />
      )}
    </ChartCard>
  );
}
