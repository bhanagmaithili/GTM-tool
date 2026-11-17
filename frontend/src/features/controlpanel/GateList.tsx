import type { PlanGate, PlanGates } from "@/shared/api/generated/model";
import { Tag, type TagColor } from "@/shared/ui";

const WORDS: Record<string, string> = { yes: "Yes", no: "Not yet", not_built: "Not built" };
const COLOR: Record<string, TagColor> = { yes: "green", no: "red", not_built: "gray" };

const describe = (g: PlanGate) => `${g.key} ${g.label}: ${WORDS[g.state] ?? g.state}. ${g.why}`;

/** The build gates G0 to G10 of a channel, each with its state and the reason. Read-only: computed by the CRM, shown behind the Standard strip. */
export function GateList({ gates }: { gates: PlanGates }) {
  return (
    <div className="flex flex-col gap-1.5 border-t border-line-subtle pt-1.5 text-xs">
      <div className="flex flex-wrap items-center gap-x-2">
        <span className="font-medium text-fg">Build gates (G0 to G10)</span>
        <span className="tabular-nums text-fg-muted">{gates.met} of 11 met</span>
      </div>
      <ul className="flex flex-col gap-1.5" aria-label="The 11 build gates">
        {gates.gates.map((g) => (
          <li key={g.key} aria-label={describe(g)} className="flex flex-col gap-0.5">
            <span className="flex flex-wrap items-center gap-1.5"><Tag color={COLOR[g.state] ?? "gray"}>{WORDS[g.state] ?? g.state}</Tag><span className="font-medium text-fg">{g.key} {g.label}</span></span>
            <span className="text-fg-muted">{g.why}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
