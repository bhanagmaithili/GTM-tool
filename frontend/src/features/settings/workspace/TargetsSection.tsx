import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Gauge, Palette, Trophy } from "lucide-react";
import { Link } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { analyticsSettings, setAnalyticsSettings, type AnalyticsSettings, type TargetMetric, type Targets } from "@/shared/api/legacySettings";
import { ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { NumberField, TimezoneSelect } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const KEY = ["settings-analytics"];

const METRICS: { key: TargetMetric; label: string; roles: ("sdr" | "ae")[] }[] = [
  { key: "calls_connected", label: "Connected calls", roles: ["sdr", "ae"] },
  { key: "emails_sent", label: "Emails sent", roles: ["sdr", "ae"] },
  { key: "demos_booked", label: "Demos booked", roles: ["sdr", "ae"] },
  { key: "demos_done", label: "Demos done", roles: ["ae"] },
  { key: "pocs_procured", label: "POCs won", roles: ["ae"] },
];

const COLUMNS = [
  { role: "sdr", period: "weekly_targets", label: "SDR · week" },
  { role: "sdr", period: "monthly_targets", label: "SDR · month" },
  { role: "ae", period: "weekly_targets", label: "AE · week" },
  { role: "ae", period: "monthly_targets", label: "AE · month" },
] as const;

type TargetSets = Pick<AnalyticsSettings, "weekly_targets" | "monthly_targets">;
type Incentive = { week: number; month: number; quarter: number; per_rep: Record<string, unknown> };
type Bands = { green_min: number; amber_min: number };

/** Saves some analytics keys whole (the server merges top-level keys only) and refreshes the numbers that use them. */
function useSaver() {
  const queryClient = useQueryClient();
  return async (changes: Partial<AnalyticsSettings>, done: string) => {
    try {
      const saved = await setAnalyticsSettings(changes);
      queryClient.setQueryData(KEY, saved);
      await queryClient.invalidateQueries({ predicate: (query) => /analytics|performance|dashboard/.test(String(query.queryKey[0])) });
      toast.success(done);
      return true;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save");
      return false;
    }
  };
}

/** The numbers every scorecard and report measures against, and the clock they run on. */
export function TargetsSection({ canEdit }: SectionProps) {
  const settings = useQuery({ queryKey: KEY, queryFn: analyticsSettings });
  const data = settings.data;
  const zone = useDraft<{ workspace_timezone: string }>(data ? { workspace_timezone: data.workspace_timezone || "UTC" } : undefined);
  const targets = useDraft<TargetSets>(data ? { weekly_targets: data.weekly_targets, monthly_targets: data.monthly_targets } : undefined);
  const incentive = useDraft<Incentive>(data ? { week: 2, month: 7, quarter: 21, per_rep: {}, ...data.incentive_targets } : undefined);
  const bands = useDraft<Bands>(data ? { green_min: 1, amber_min: 0.7, ...data.rag_bands } : undefined);
  const save = useSaver();
  if (settings.isLoading) return <Skeleton className="h-96" />;
  if (settings.error || !zone.draft || !targets.draft || !incentive.draft || !bands.draft) return <ErrorState title="Couldn't load the targets" />;
  const note = canEdit ? undefined : "Only admins can change targets.";
  const z = zone.draft;
  const t = targets.draft;
  const setTarget = (period: keyof TargetSets, role: string, metric: TargetMetric, n: number) =>
    targets.patch({ [period]: { ...t[period], [role]: { ...t[period][role], [metric]: n } as Targets } });
  const inc = incentive.draft;
  const b = bands.draft;

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Workspace time zone"
        icon={<Clock aria-hidden className="size-4 text-fg-muted" />}
        description="Days, weeks and months in every dashboard and report start and end in this zone."
        save={{ dirty: zone.dirty, onSave: () => void save(z, "Time zone saved").then((ok) => ok && zone.commit(z)), onDiscard: zone.discard }}
        readOnlyNote={note}
      >
        <SettingRow label="Time zone" description="Pick where most of the team works; reps elsewhere still see their own local times on records.">
          <TimezoneSelect label="Workspace time zone" value={z.workspace_timezone} disabled={!canEdit} onChange={(workspace_timezone) => zone.patch({ workspace_timezone })} />
        </SettingRow>
      </SettingsCard>

      <SettingsCard
        title="Activity targets"
        icon={<Gauge aria-hidden className="size-4 text-fg-muted" />}
        description="What each SDR and AE aims for. Scorecards colour each number by how close it is."
        save={{ dirty: targets.dirty, onSave: () => void save(t, "Targets saved").then((ok) => ok && targets.commit(t)), onDiscard: targets.discard, label: "Save targets" }}
        readOnlyNote={note}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
                <th className="px-4 py-2 font-medium">Activity</th>
                {COLUMNS.map((column) => (
                  <th key={column.label} className="px-2 py-2 font-medium">
                    {column.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {METRICS.map((metric) => (
                <tr key={metric.key}>
                  <td className="px-4 py-2 text-fg">{metric.label}</td>
                  {COLUMNS.map((column) => (
                    <td key={column.label} className="px-2 py-2">
                      {metric.roles.includes(column.role) ? (
                        <NumberField
                          label={`${metric.label}, ${column.label}`}
                          value={t[column.period]?.[column.role]?.[metric.key] ?? 0}
                          min={0}
                          max={100000}
                          disabled={!canEdit}
                          onChange={(n) => setTarget(column.period, column.role, metric.key, n)}
                        />
                      ) : (
                        <span className="text-xs text-fg-subtle">Not tracked</span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SettingsCard>

      <SettingsCard
        title="SDR qualified-lead target"
        icon={<Trophy aria-hidden className="size-4 text-fg-muted" />}
        description={
          <>
            {"Qualified leads each SDR should source; the SDR incentive pays out against it. Set a different number for one SDR in "}
            <Link to="/sales-analytics/incentives" className="text-fg underline-offset-2 hover:underline">
              Sales Analytics → Incentive
            </Link>
            .
          </>
        }
        status={Object.keys(inc.per_rep ?? {}).length ? <Tag color="blue">{`${Object.keys(inc.per_rep).length} SDRs set individually`}</Tag> : undefined}
        save={{
          dirty: incentive.dirty,
          onSave: () => void save({ incentive_targets: inc }, "Incentive target saved").then((ok) => ok && incentive.commit(inc)),
          onDiscard: incentive.discard,
        }}
        readOnlyNote={note}
      >
        {(["week", "month", "quarter"] as const).map((period) => (
          <SettingRow key={period} label={`Per ${period}`}>
            <NumberField
              label={`Qualified leads per ${period}`}
              value={inc[period]}
              min={0}
              max={1000}
              unit="qualified leads"
              disabled={!canEdit}
              onChange={(n) => incentive.patch({ [period]: n })}
            />
          </SettingRow>
        ))}
      </SettingsCard>

      <SettingsCard
        title="Scorecard colours"
        icon={<Palette aria-hidden className="size-4 text-fg-muted" />}
        description="How close to target a number must be to show green or amber; anything lower is red."
        save={{
          dirty: bands.dirty,
          onSave: () => void save({ rag_bands: b }, "Scorecard colours saved").then((ok) => ok && bands.commit(b)),
          onDiscard: bands.discard,
          disabled: b.amber_min > b.green_min,
        }}
        readOnlyNote={note}
      >
        <SettingRow label={<Tag color="green">Green</Tag>} description="On track.">
          <NumberField
            label="Green from, percent of target"
            value={Math.round(b.green_min * 100)}
            min={1}
            max={200}
            unit="% of target or more"
            disabled={!canEdit}
            onChange={(n) => bands.patch({ green_min: n / 100 })}
          />
        </SettingRow>
        <SettingRow label={<Tag color="amber">Amber</Tag>} description={b.amber_min > b.green_min ? "Must be below green." : "Behind, but catching up is realistic."}>
          <NumberField
            label="Amber from, percent of target"
            value={Math.round(b.amber_min * 100)}
            min={0}
            max={200}
            unit="% of target or more"
            disabled={!canEdit}
            onChange={(n) => bands.patch({ amber_min: n / 100 })}
          />
        </SettingRow>
      </SettingsCard>
    </div>
  );
}
