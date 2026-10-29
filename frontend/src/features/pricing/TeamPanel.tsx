import { cn } from "@/shared/lib/cn";
import { Tag } from "@/shared/ui";
import { classScale } from "./deal";
import { perHour } from "./format";
import { BAND_DOT, BAND_FILL } from "./bands";
import { BANDS, CONFIG, type Band, type TeamResult } from "./pricing";

/** The team as one bar, each band its share of the people. */
export function MixBar({ people, total }: { people: Record<Band, number>; total: number }) {
  let x = 0;
  return (
    <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="h-2 w-full overflow-hidden rounded-full" role="img" aria-label="Team mix">
      <rect x="0" y="0" width="100" height="6" className="fill-surface-overlay" />
      {BANDS.filter((band) => people[band] > 0).map((band) => {
        const width = (people[band] / total) * 100;
        const rect = <rect key={band} x={x} y="0" width={width} height="6" className={BAND_FILL[band]} />;
        x += width;
        return rect;
      })}
    </svg>
  );
}

/** §6.2's strip, drawn: the team, where it sits on the complexity scale, and (internal) which pitch to lead with. */
export function TeamPanel({ team, people, safe }: { team: TeamResult; people: Record<Band, number>; safe: boolean }) {
  const scale = classScale(team.ratio);
  const pitch =
    team.pitch === "Hours"
      ? `Lead with hours. Their people cost about ${perHour(team.clientCostPerHour)} against our ${perHour(team.ourRate)}.`
      : "Lead with capacity: add compute, not headcount. Don't quote a per-hour price. Show Token and BYOM alongside.";
  return (
    <section className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4" aria-label="Team">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs text-fg-muted">Team</p>
          <p className="text-2xl font-semibold tracking-tight text-fg tabular-nums">{`${team.total} ${team.total === 1 ? "person" : "people"}`}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Tag color={team.pitch === "Capacity" ? "teal" : "blue"}>{`Pitch: ${team.pitch}`}</Tag>
          <Tag color={team.uplift > 1 ? "orange" : "gray"}>{team.uplift > 1 ? `Uplift ×${team.uplift}` : "No uplift"}</Tag>
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <MixBar people={people} total={team.total} />
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
          {BANDS.filter((band) => people[band] > 0).map((band) => (
            <span key={band} className="flex items-center gap-1.5 tabular-nums">
              <span aria-hidden className={cn("size-2 rounded-full", BAND_DOT[band])} />
              {`${people[band]} ${CONFIG.bands[band].label.toLowerCase()} · ${Math.round((people[band] / team.total) * 100)}%`}
            </span>
          ))}
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <div className="grid grid-cols-5 gap-1" role="list" aria-label="Complexity class">
          {scale.classes.map((c, i) => (
            <div
              key={c.name}
              role="listitem"
              aria-current={i === scale.current ? "true" : undefined}
              className={cn(
                "rounded-md px-1 py-1.5 text-center text-[11px] leading-tight",
                i === scale.current ? "bg-accent font-semibold text-accent-fg" : "bg-surface-raised text-fg-muted",
                i === scale.current && team.classAssumed && "bg-accent-soft text-fg",
              )}
            >
              {c.name}
              <span className="block text-[10px] font-normal opacity-80">{c.to === null ? `> ${c.from}` : i === 0 ? `≤ ${c.to}` : `${c.from}–${c.to}`}</span>
            </div>
          ))}
        </div>
        <p className="text-xs text-fg-muted">
          {team.classAssumed
            ? "Implementations not given yet, so this assumes Standard."
            : `${team.ratio?.toFixed(1)} implementations a year per person puts them in ${team.className}.`}
        </p>
      </div>
      {safe ? null : <p className="rounded-md bg-accent-soft px-3 py-2 text-sm text-fg">{pitch}</p>}
    </section>
  );
}
