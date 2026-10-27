import { ListChecks, Plus } from "lucide-react";

import { Button } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import type { SopStage } from "./sopStages";

/** Which of the sales SOP's stages the pipeline is missing, added in its order with one click (then saved with the pipeline). */
export function SopCheck({ missing, onAdd }: { missing: SopStage[]; onAdd: () => void }) {
  if (!missing.length) return null;
  return (
    <SettingsCard
      title="Your sales process"
      icon={<ListChecks aria-hidden className="size-4 text-fg-muted" />}
      description="The Sales Lifecycle SOP in the Data room has stages the pipeline doesn't. Until it does, a deal waiting on them sits in Commercial negotiation and its stall time is invisible."
    >
      <div className="flex flex-col gap-3 px-4 py-3">
        <ul className="flex flex-col gap-2">
          {missing.map((sop) => (
            <li key={sop.step} className="flex items-baseline gap-2 text-sm">
              <span className="shrink-0 rounded bg-surface-overlay px-1.5 text-xs font-medium text-fg-muted tabular-nums">SOP {sop.step}</span>
              <span>
                <span className="font-medium text-fg">{sop.label}</span>
                <span className="text-fg-muted">
                  {" "}
                  · {sop.why}. Stalls after {sop.stage.stall_days} business days, {Math.round((sop.stage.probability ?? 0) * 100)}% win odds.
                </span>
              </span>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" onClick={onAdd}>
            <Plus /> {missing.length === 1 ? "Add it" : `Add all ${missing.length}`}
          </Button>
          <p className="text-xs text-fg-muted">They go in before Commercial negotiation, as in the SOP; review them, then save the pipeline.</p>
        </div>
        <p className="text-xs text-fg-subtle">The SOP&apos;s hand-off, prep call and discovery close-out are tracked on each meeting: its L1/L2/L3 level and outcome.</p>
      </div>
    </SettingsCard>
  );
}
