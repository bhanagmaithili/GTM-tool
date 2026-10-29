import { LayoutGrid, Sparkles } from "lucide-react";
import { useState } from "react";

import { useGetFeatureUse } from "@/shared/api/generated/adoption/adoption";
import type { AdoptionReport, FeatureUse } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { ErrorState, Segmented, Skeleton } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";

// The roles with their own column, in the order the team thinks of them; anyone else is in Others.
const ROLES = [
  ["sdr", "SDRs"],
  ["ae", "AEs"],
  ["admin", "Admins"],
] as const;
const others = (byRole: Record<string, number>) => Object.entries(byRole).reduce((sum, [role, n]) => sum + (ROLES.some(([r]) => r === role) ? 0 : n), 0);

function Table({ features, report }: { features: FeatureUse[]; report: AdoptionReport }) {
  const teamOthers = others(report.team);
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] text-sm">
        <thead>
          <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
            <th className="px-4 py-2 font-medium">Feature</th>
            {ROLES.map(([role, label]) => (
              <th key={role} className="px-2 py-2 text-right font-medium">
                {label} <span className="font-normal text-fg-subtle">of {report.team[role] ?? 0}</span>
              </th>
            ))}
            <th className="px-2 py-2 text-right font-medium">
              Others <span className="font-normal text-fg-subtle">of {teamOthers}</span>
            </th>
            <th className="px-4 py-2 text-right font-medium" title="Each person counts once a day they used it">
              Person-days
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {features.map((f) => (
            <tr key={f.key} className={cn(!f.people && "text-fg-subtle")}>
              <td className="px-4 py-2">{f.people ? <span className="text-fg">{f.label}</span> : `${f.label} · nobody`}</td>
              {ROLES.map(([role]) => (
                <td key={role} className="px-2 py-2 text-right tabular-nums">
                  {f.by_role[role] ?? 0}
                </td>
              ))}
              <td className="px-2 py-2 text-right tabular-nums">{others(f.by_role)}</td>
              <td className="px-4 py-2 text-right tabular-nums">{formatNumber(f.days)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Which parts of the CRM the team relies on and which nobody opens: counts of people and days, never what they did. */
export function FeatureUseSection(_props: SectionProps) {
  const [days, setDays] = useState<"7" | "28" | "90">("28");
  const usage = useGetFeatureUse({ days: Number(days) });
  const r = usage.data;
  const period = (
    <Segmented
      label="Period"
      value={days}
      onChange={setDays}
      options={[
        { value: "7", label: "7 days" },
        { value: "28", label: "4 weeks" },
        { value: "90", label: "90 days" },
      ]}
    />
  );
  if (usage.isLoading) return <Skeleton className="h-64" />;
  if (usage.error || !r) return <ErrorState title="Feature use didn't load" />;
  const pages = r.features.filter((f) => f.group === "Pages");
  const ai = r.features.filter((f) => f.group === "AI");
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Pages"
        icon={<LayoutGrid aria-hidden className="size-4 text-fg-muted" />}
        description={
          r.tracked_since
            ? `Who opened each page in the period, by role. Counted since ${formatDay(r.tracked_since)}.`
            : "Who opens each page, by role. Counting starts as people use the app."
        }
        actions={period}
      >
        <Table features={pages} report={r} />
      </SettingsCard>
      <SettingsCard
        title="AI and prep"
        icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}
        description="Who ran research and preps, pasted their own prep notes, or asked Zippy, from each run's own record. Spend is under AI usage."
      >
        <Table features={ai} report={r} />
      </SettingsCard>
    </div>
  );
}
