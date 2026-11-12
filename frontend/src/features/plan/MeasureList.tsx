import type { Measure } from "@/shared/api/generated/model";
import { Tooltip } from "@/shared/ui";
import { FigureLink } from "./FigureLink";
import { Meter } from "./Meter";
import { percentText, show } from "./planFormat";

/** Each number against its target, with how far along it is; one the CRM can't measure yet says so. */
export function MeasureList({ measures, line, notes, links }: { measures: Measure[]; line: number; notes?: Record<string, string>; links?: Record<string, string> }) {
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {measures.map((m) => (
        <li key={m.key} className="flex flex-col gap-1.5 py-2.5">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            {m.help ? (
              <Tooltip content={m.help}>
                <span className="cursor-help text-fg">{m.label}</span>
              </Tooltip>
            ) : (
              <span className="text-fg">{m.label}</span>
            )}
            {m.tracked ? (
              <span className="shrink-0 text-fg-muted tabular-nums">
                <span className="font-medium text-fg">
                  <FigureLink to={links?.[m.key]} count={m.value}>
                    {show(m.value, m.unit)}
                  </FigureLink>
                </span>
                {m.target !== null && m.target !== undefined ? ` of ${show(m.target, m.unit)}` : ""}
                {m.percent !== null && m.percent !== undefined ? ` · ${percentText(m.percent)}` : ""}
              </span>
            ) : (
              <Tooltip content="The CRM isn't recording this yet, so it isn't counted and isn't held against you.">
                <span className="shrink-0 text-xs text-fg-subtle">Not recorded yet</span>
              </Tooltip>
            )}
          </div>
          {m.tracked && m.target ? <Meter percent={m.percent} marks={[line]} line={line} /> : null}
          {notes?.[m.key] ? <p className="text-xs text-fg-subtle">{notes[m.key]}</p> : null}
        </li>
      ))}
    </ul>
  );
}
