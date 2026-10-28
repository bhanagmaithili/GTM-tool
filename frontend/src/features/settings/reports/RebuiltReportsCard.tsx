import { useQueryClient } from "@tanstack/react-query";
import { Scale, Sparkles } from "lucide-react";
import { useState } from "react";

import type { ReportSettingsView, ReportSwitch, ReportSwitchKey as ReportKey } from "@/shared/api/generated/model";
import { getGetReportSettingsQueryKey, setReportEngine, useGetReportSettings } from "@/shared/api/generated/reports/reports";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { CompareDialog } from "./CompareDialog";
import { PodRosterCard } from "./PodRosterCard";

const WHAT: Record<ReportKey, string> = {
  us: "Calls read from the disposition picked, outcomes that add up, prospects booked counted once, targets, team totals and links.",
  india: "The same as the US pod, with the India pod's own sales day.",
  activity: "Calls counted the way the pod reports count them, plus WhatsApp, prospects booked and each rep against their weekly targets.",
  digest: "Each deal's net stage move, won and lost first, flagged accounts once, DND prospects that were always missing, and imports by kind.",
};

function describe(report: ReportSwitch): string {
  if (report.engine === "classic") return `${WHAT[report.key]} Compare the two before switching.`;
  const since = report.since ? `Rebuilt since ${formatDay(report.since)}.` : "Rebuilt.";
  return report.notes_until ? `${since} Its emails explain what changed until ${formatDay(report.notes_until)}.` : since;
}

/** Each scheduled report's rebuilt version: compare it with the classic one for the same period, then switch it on. */
export function RebuiltReportsCard() {
  const queryClient = useQueryClient();
  const query = useGetReportSettings();
  const [comparing, setComparing] = useState<ReportSwitch | null>(null);
  const [saving, setSaving] = useState<ReportKey | null>(null);
  if (query.isLoading) return <Skeleton className="h-56" />;
  const view = query.data;
  if (query.error || !view) return <ErrorState title="The rebuilt reports didn't load" />;
  const switched = view.reports.filter((r) => r.engine === "new").length;

  const flip = async (report: ReportSwitch, on: boolean) => {
    const question = on
      ? `From its next scheduled send, everyone on the ${report.name.toLowerCase()}'s list gets the rebuilt version. Switch it on?`
      : `Go back to the classic ${report.name.toLowerCase()} from its next send?`;
    if (!window.confirm(question)) return;
    setSaving(report.key);
    try {
      const saved: ReportSettingsView = await setReportEngine(report.key, { engine: on ? "new" : "classic" });
      queryClient.setQueryData(getGetReportSettingsQueryKey(), saved);
      toast.success(on ? `The ${report.name.toLowerCase()} now sends the rebuilt version` : `The ${report.name.toLowerCase()} is back on the classic version`);
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "Couldn't switch it");
    } finally {
      setSaving(null);
    }
  };

  return (
    <>
      <SettingsCard
        id="rebuilt-reports"
        title="Rebuilt reports"
        icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag color={switched ? "green" : undefined}>{`${switched} of ${view.reports.length} switched on`}</Tag>}
        description="Every report has a rebuilt version that counts the same way across reports. The schedule, the list and test sends below stay as they are; switching changes only what the email says."
        readOnlyNote={view.can_manage ? undefined : "Admins, and roles that can manage reports, compare and switch them."}
      >
        {view.reports.map((report) => (
          <SettingRow key={report.key} label={report.name} description={describe(report)}>
            <span className="flex flex-wrap items-center gap-3">
              {view.can_manage ? (
                <Button size="sm" variant="ghost" onClick={() => setComparing(report)}>
                  <Scale /> Compare
                </Button>
              ) : null}
              <Switch
                checked={report.engine === "new"}
                disabled={!view.can_manage || saving !== null}
                label={`Send the rebuilt ${report.name.toLowerCase()}`}
                onChange={(on) => void flip(report, on)}
              />
            </span>
          </SettingRow>
        ))}
      </SettingsCard>
      <PodRosterCard view={view} />
      {comparing ? <CompareDialog report={comparing.key} name={comparing.name} onClose={() => setComparing(null)} /> : null}
    </>
  );
}
