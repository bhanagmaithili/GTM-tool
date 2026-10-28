import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Gauge, Palette } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { analyticsSettings, setAnalyticsSettings, type AnalyticsSettings, type TargetMetric, type Targets } from "@/shared/api/legacySettings";
import { ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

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
type Bands = { green_min: number; amber_min: number };

/** Saves some analytics keys whole (the server merges top-level keys only) and refreshes the numbers that use them. */
function useSaver() {
  const queryClient = useQueryClient();
  return async (changes: Partial<AnalyticsSettings>, done: string) => {
    try {
      const saved = await setAnalyticsSettings(changes);
      queryClient.setQueryData(KEY, saved);
      await queryClient.invalidateQueries({ predicate: (query) => /analytics|performance|dashboard|scorecard/.test(String(query.queryKey[0])) });
      toast.success(done);
      return true;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save");
      return false;
    }
  };
}

/**
 * The weekly and monthly numbers My day, Sales analytics and the pod reports measure against, and how close to them
 * shows green or amber. Each card saves on its own and holds for every period, unlike the dated plan numbers above.
 */
export function ScorecardTargets({ editable }: { editable: boolean }) {
  const settings = useQuery({ queryKey: KEY, queryFn: analyticsSettings });
  const data = settings.data;
  const targets = useDraft<TargetSets>(data ? { weekly_targets: data.weekly_targets, monthly_targets: data.monthly_targets } : undefined);
  const bands = useDraft<Bands>(data ? { green_min: 1, amber_min: 0.7, ...data.rag_bands } : undefined);
  const save = useSaver();
  if (settings.isLoading) return <Skeleton className="h-64" />;
  if (settings.error || !targets.draft || !bands.draft) return <ErrorState title="Couldn't load the scorecard targets" />;
  const note = editable ? undefined : "Only admins and the Head of Sales change the targets.";
  const t = targets.draft;
  const setTarget = (period: keyof TargetSets, role: string, metric: TargetMetric, n: number) =>
    targets.patch({ [period]: { ...t[period], [role]: { ...t[period][role], [metric]: n } as Targets } });
  const b = bands.draft;

  return (
    <>
      <SettingsCard
        title="Weekly and monthly targets"
        icon={<Gauge aria-hidden className="size-4 text-fg-muted" />}
        description="What My day, Sales analytics and the pod reports measure each SDR and AE against. Saved on its own, and it holds for every week and month, past ones included."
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
                          disabled={!editable}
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
        title="Scorecard colours"
        icon={<Palette aria-hidden className="size-4 text-fg-muted" />}
        description="How close to its weekly or monthly target a number must be to show green or amber on My day, in Sales analytics and in the pod reports; anything lower is red."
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
            disabled={!editable}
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
            disabled={!editable}
            onChange={(n) => bands.patch({ amber_min: n / 100 })}
          />
        </SettingRow>
      </SettingsCard>
    </>
  );
}
