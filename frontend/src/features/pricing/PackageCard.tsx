import { cn } from "@/shared/lib/cn";
import { Badge, Button, Input, Tag, type BadgeTone } from "@/shared/ui";
import { hourLimits } from "./deal";
import { fairUse, hours, percent, perHour, range, setup, usd } from "./format";
import { CONFIG, type FloorStatus, type PackageKey, type PackageResult } from "./pricing";

const FLOOR: Record<FloorStatus, { tone: BadgeTone; label: string }> = {
  ok: { tone: "success", label: "OK, no approval" },
  approval: { tone: "warning", label: "Needs deal desk approval" },
  not_allowed: { tone: "danger", label: "Not allowed: offer BYOM instead" },
};

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="text-base font-semibold break-words text-fg tabular-nums">{value}</p>
      {hint ? <p className="truncate text-xs text-fg-subtle">{hint}</p> : null}
    </div>
  );
}

/** Share of the client's productive hours on a 0–50% scale, with the 20–25% pitch target shaded. */
function CapacityGauge({ share }: { share: number }) {
  const at = Math.min(share, 0.5) * 200;
  return (
    <div className="flex flex-col gap-1">
      <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 w-full overflow-hidden rounded-full" role="img" aria-label={`${percent(share)} of their productive hours`}>
        <rect x="0" y="0" width="100" height="6" className="fill-surface-overlay" />
        <rect x="40" y="0" width="10" height="6" className="fill-success-soft" />
        <rect x="0" y="0" width={at} height="6" className={share >= 0.2 && share <= 0.25 ? "fill-success" : "fill-accent"} />
      </svg>
      <p className="text-xs text-fg-muted">{`${percent(share)} of their productive hours · aim for 20–25%`}</p>
    </div>
  );
}

interface Props {
  p: PackageResult;
  pitch: "Capacity" | "Hours";
  safe: boolean;
  lead: boolean;
  override: string;
  onOverride: (key: PackageKey, value: string) => void;
}

/** One package: the range to say out loud first, then (internal) the numbers behind it and the pool override. */
export function PackageCard({ p, pitch, safe, lead, override, onOverride }: Props) {
  const limits = hourLimits(p.standardHours);
  return (
    <section className={cn("flex min-w-0 flex-col gap-3 rounded-lg border bg-surface p-4", lead ? "border-accent/40 shadow-sm" : "border-line")} aria-label={p.name}>
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-fg">{p.name}</h3>
        {p.addOn ? <Tag color="purple">Add-on</Tag> : null}
        <Tag color={pitch === "Capacity" ? "teal" : "blue"} className="ml-auto">{`Pitch: ${pitch}`}</Tag>
      </header>
      <div>
        <p className="text-xs text-fg-muted">Range to quote</p>
        <p className={cn("font-semibold tracking-tight text-fg tabular-nums", lead ? "text-4xl" : "text-3xl")}>{range(p.range)}</p>
      </div>
      <p className="text-sm">
        <span className="text-fg-muted">Setup, one-time: </span>
        <span className="font-medium text-fg tabular-nums">{setup(p.setup)}</span>
        <span className="block text-xs text-fg-subtle">Never waived. Counts toward P1 setup on upgrade.</span>
      </p>
      {safe ? null : (
        <div className="flex flex-col gap-3 rounded-md bg-surface-raised p-3">
          <p className="text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Internal</p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Stat label="Annual fee" value={usd(p.annualFee)} hint={p.atMinimum ? "At the minimum" : undefined} />
            {p.includedHours === null && p.tokensBillions === null ? (
              <Stat label="Fair-use limit" value="No limit" hint="Client pays its own model costs" />
            ) : (
              <Stat label="Fair-use limit" value={fairUse(p)} />
            )}
            {p.pricePerHour !== null ? <Stat label="Price per hour" value={perHour(p.pricePerHour)} hint={`Overage ${perHour(p.overagePerHour ?? 0)}`} /> : null}
            {p.topUpBlock !== null ? <Stat label={`Top-up, ${CONFIG.topup.block_hours.toLocaleString("en-US")} hrs`} value={usd(p.topUpBlock)} /> : null}
            {p.extraPeople !== null ? <Stat label="Like hiring" value={`≈ ${p.extraPeople} people`} /> : null}
            {p.alternatives ? <Stat label="Also offer" value={`BYOM ${usd(p.alternatives.byom)}`} hint={`Token ${usd(p.alternatives.token)}`} /> : null}
          </div>
          {p.shareOfCapacity !== null ? <CapacityGauge share={p.shareOfCapacity} /> : null}
          {p.includedHours !== null ? (
            <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
              <label htmlFor={`override-${p.key}`} className="text-xs text-fg-muted">
                {`Include more hours to win the deal. The fee stays ${usd(p.annualFee)}; standard is ${hours(p.standardHours)}.`}
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <Input id={`override-${p.key}`} type="number" inputMode="numeric" min={0} placeholder="Hours" value={override}
                       onChange={(e) => onOverride(p.key, e.target.value)} className="h-8 w-28 tabular-nums" />  {/* prettier-ignore */}
                <Button size="xs" variant="secondary" onClick={() => onOverride(p.key, String(limits.noApproval))}>{`Max without approval · ${limits.noApproval.toLocaleString("en-US")}`}</Button>
                <Button size="xs" variant="secondary" onClick={() => onOverride(p.key, String(limits.withApproval))}>{`Max with deal desk · ${limits.withApproval.toLocaleString("en-US")}`}</Button>
                {override ? (
                  <Button size="xs" variant="ghost" onClick={() => onOverride(p.key, "")}>
                    Clear
                  </Button>
                ) : null}
              </div>
              {p.floor?.status === "ignored" ? <p className="text-xs text-warning">Override must be above the standard hours</p> : null}
              {p.floor && p.floor.status !== "ignored" ? (
                <p className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                  <Badge tone={FLOOR[p.floor.status].tone}>{FLOOR[p.floor.status].label}</Badge>
                  {`${perHour(p.floor.newPricePerHour)} against ${perHour(p.floor.defaultPricePerHour)} standard`}
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
