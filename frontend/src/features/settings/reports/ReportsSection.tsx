import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { analyticsSettings, setAnalyticsSettings } from "@/shared/api/legacySettings";
import { Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { EmailListField } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { PodReportCard } from "./PodReportCard";
import { RebuiltReportsCard } from "./RebuiltReportsCard";
import { RunReportCard } from "./RunReportCard";
import { WeeklyReportCard } from "./WeeklyReportCard";

/** Everyone listed gets an email on every deal stage move. */
function StageAlertsCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings-analytics"], queryFn: analyticsSettings });
  const source = settings.data ? { emails: settings.data.stage_change_alert_emails ?? [] } : undefined;
  const { draft, patch, dirty, discard, commit } = useDraft<{ emails: string[] }>(source);
  const [valid, setValid] = useState(true);
  if (!draft) return <Skeleton className="h-32" />;
  const onSave = async () => {
    try {
      const saved = await setAnalyticsSettings({ stage_change_alert_emails: draft.emails });
      queryClient.setQueryData(["settings-analytics"], saved);
      commit({ emails: saved.stage_change_alert_emails ?? [] });
      toast.success(draft.emails.length ? "Stage alerts saved" : "Stage alerts are off");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save stage alerts");
    }
  };
  return (
    <SettingsCard
      id="stage-alerts"
      title="Stage-change alerts"
      icon={<BellRing aria-hidden className="size-4 text-fg-muted" />}
      status={source?.emails.length ? <Tag color="green">{`${source.emails.length} getting them`}</Tag> : <Tag>Off</Tag>}
      description="An email for every deal stage move: the deal, the move, who made it and when. Leave the list empty to turn them off."
      save={{
        dirty,
        onSave: () => void onSave(),
        onDiscard: () => {
          setValid(true);
          discard();
        },
        disabled: !valid,
      }}
      readOnlyNote={canEdit ? undefined : "Only admins and whoever manages the reports change who gets stage alerts."}
    >
      <SettingRow stacked label="Who gets them">
        <EmailListField
          label="Who gets stage alerts"
          value={draft.emails}
          disabled={!canEdit}
          placeholder="Nobody: alerts are off"
          onChange={(emails, ok) => {
            patch({ emails });
            setValid(ok);
          }}
        />
      </SettingRow>
    </SettingsCard>
  );
}

/** Every automatic report in one place: when each goes out, who gets it, and a way to check it first. */
export function ReportsSection({ me, canEdit }: SectionProps) {
  const isAdmin = me.is_admin && !me.impersonated_by;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-fg-muted">
        Reports go out from the report sender mailbox set in Integrations & sync. Test copies go to you alone; “Send to the list now” emails everyone on that report’s list.
      </p>
      <RebuiltReportsCard />
      {canEdit ? <RunReportCard me={me} /> : null}
      <PodReportCard pod="us" canEdit={canEdit} me={me} />
      <PodReportCard pod="india" canEdit={canEdit} me={me} />
      <WeeklyReportCard report="digest" canEdit={isAdmin} me={me} />
      <WeeklyReportCard report="activity" canEdit={isAdmin} me={me} />
      {/* The server lets "Manage pod reports" keep this list too (SETTING_PERMISSIONS in the classic performance settings). */}
      <StageAlertsCard canEdit={canEdit} />
    </div>
  );
}
