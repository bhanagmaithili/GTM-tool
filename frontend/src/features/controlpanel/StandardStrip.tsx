import { useState } from "react";

import type { PlanGates, PlanStandard, PlanStandardPoint } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Tag, type TagColor } from "@/shared/ui";
import { GateList } from "./GateList";

const WORDS: Record<string, string> = { yes: "Yes", no: "Not yet", not_built: "Not built" };
const COLOR: Record<string, TagColor> = { yes: "green", no: "red", not_built: "gray" };
const MARK: Record<string, string> = { yes: "border-green-600 bg-green-500", no: "border-red-500 bg-transparent", not_built: "border-dashed border-fg-subtle bg-transparent" };

const describe = (p: PlanStandardPoint) => `${p.label}: ${WORDS[p.state] ?? p.state}. ${p.why}`;

/** Rakesh's 7 points for a channel as seven marks and "n of 7". Tap or click it to read each point with its state and the reason. Read-only: computed by the CRM from what it holds. */
export function StandardStrip({ standard, gates }: { standard: PlanStandard; gates?: PlanGates | null }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <button type="button" aria-expanded={open} aria-label={`The Standard: ${standard.ticks} of 7 points met. ${open ? "Hide" : "Show"} the points`} title="Rakesh's 7 points for a channel" onClick={() => setOpen(!open)}
        className="flex min-h-8 flex-wrap items-center gap-x-2 gap-y-1 text-left">
        <span className="flex items-center gap-1" aria-hidden>
          {standard.points.map((p) => <span key={p.key} title={describe(p)} className={cn("size-2.5 rounded-full border", MARK[p.state] ?? MARK.no)} />)}
        </span>
        <span className="text-xs font-medium tabular-nums text-fg">{standard.ticks} of 7</span>
        {standard.open_flags ? <Tag color="amber">{standard.open_flags} {standard.open_flags === 1 ? "piece" : "pieces"} with open Checker flags</Tag> : null}
      </button>
      {open ? (
        <div className="flex flex-col gap-1.5">
        <ul className="flex flex-col gap-1.5 text-xs" aria-label="The 7 points">
          {standard.points.map((p) => (
            <li key={p.key} aria-label={describe(p)} className="flex flex-col gap-0.5">
              <span className="flex flex-wrap items-center gap-1.5"><Tag color={COLOR[p.state] ?? "gray"}>{WORDS[p.state] ?? p.state}</Tag><span className="font-medium text-fg">{p.label}</span></span>
              <span className="text-fg-muted">{p.why}</span>
            </li>
          ))}
        </ul>
        {gates ? <GateList gates={gates} /> : null}
        </div>
      ) : null}
    </div>
  );
}
