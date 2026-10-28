import type { Measure } from "@/shared/api/generated/model";
import { Tooltip } from "@/shared/ui";
import { Meter } from "./Meter";
import { percentText, show } from "./planFormat";

/** Each number against its target, with how far along it is; one the CRM can't measure yet says so. */
export function MeasureList({ measures, line }: { measures: Measure[]; line: number }) {
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {measures.map((m) => (
        <li key={m.key} className="flex flex-col gap-1.5 py-2.5">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="text-fg">{m.label}</span>
            {m.tracked ? (
              <span className="shrink-0 text-fg-muted tabular-nums">
                <span className="font-medium text-fg">{show(m.value, m.unit)}</span>
                {m.target !== null && m.target !== undefined ? ` of ${show(m.target, m.unit)}` : ""}
                {m.percent !== null && m.percent !== undefined ? ` · ${percentText(m.percent)}` : ""}
              </span>
            ) : (
              <Tooltip content="Nothing to measure yet this month.">
                <span className="shrink-0 text-xs text-fg-subtle">Not measured yet</span>
              </Tooltip>
            )}
          </div>
          {m.tracked && m.target ? <Meter percent={m.percent} marks={[line]} line={line} /> : null}
        </li>
      ))}
    </ul>
  );
}
