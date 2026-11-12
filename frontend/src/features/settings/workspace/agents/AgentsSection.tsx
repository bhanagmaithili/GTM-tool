import { useQueryClient } from "@tanstack/react-query";
import { History, Hourglass, Link2 } from "lucide-react";
import { useRef, useState } from "react";

import { getGetSourcingSettingsQueryKey, getListSourcingRunsQueryKey, saveSourcingWindows, useGetSourcingSettings } from "@/shared/api/generated/sourcing/sourcing";
import type { ExclusionWindows, MotionSettingsMotion, RunStartMotion, SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, ErrorState, Skeleton, toast } from "@/shared/ui";
import { RunLog } from "@/features/sourcing/RunLog";
import { TestRunDialog } from "@/features/sourcing/TestRunDialog";
import type { SectionProps } from "@/features/settings/sectionProps";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { IntentCard } from "./IntentCard";
import { MotionCard } from "./MotionCard";
import { RatesCard } from "./RatesCard";
import { PartnerSdrCard } from "./PartnerSdrCard";
import { ProspectingCard } from "./ProspectingCard";
import { LinkedInHistoryCard } from "@/features/settings/watchtower/LinkedInHistoryCard";
import { LinkedInSendCard } from "./LinkedInSendCard";
import { SalesNavCard } from "./SalesNavCard";
import { SlotsCard } from "./SlotsCard";
import { WatchListCard } from "@/features/settings/workspace/watchlist/WatchListCard";
import { CreditGuards } from "@/features/settings/admin/CreditGuards";
import { ProviderSpendCard } from "@/features/settings/admin/ProviderSpendCard";
import { SourcingSourcesCard } from "@/features/settings/admin/SourcingSourcesCard";

const WINDOWS: { key: keyof ExclusionWindows; label: string; description?: string; max: number; unit: string }[] = [
  { key: "not_a_fit", label: "Not a fit", description: "Deals in Not fit, and accounts ignored as not a fit.", max: 120, unit: "months" },
  { key: "review_later", label: "Review later", description: "The default for accounts ignored to review later.", max: 120, unit: "months" },
  { key: "churned", label: "Churned", max: 120, unit: "months" },
  { key: "cold", label: "Cold", max: 120, unit: "months" },
  { key: "closed_lost", label: "Closed lost", max: 120, unit: "months" },
  { key: "on_hold", label: "On hold", description: "Used when a deal has no revisit date.", max: 120, unit: "months" },
  { key: "backlog_floor", label: "Backlog floor", description: "Alert when the unassigned backlog falls below this.", max: 100000, unit: "accounts" },
];

function WindowsCard({ view, onSaved }: { view: SourcingSettingsView; onSaved: (view: SourcingSettingsView) => void }) {
  const { draft, patch, dirty, discard } = useDraft(view.windows);
  const [saving, setSaving] = useState(false);
  if (!draft) return null;
  const save = async () => {
    setSaving(true);
    try {
      onSaved(await saveSourcingWindows(draft));
      toast.success("Exclusion windows saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the windows");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      title="Exclusion windows"
      icon={<Hourglass aria-hidden className="size-4 text-fg-muted" />}
      description="How long a company stays out of research, from the day it entered the stage. Once all its windows have passed it can be researched again, and comes back with its past context."
      save={view.can_edit ? { dirty, saving, onSave: save, onDiscard: discard } : undefined}
    >
      {WINDOWS.map((window) => (
        <SettingRow key={window.key} label={window.label} description={window.description}>
          <NumberField label={window.label} value={draft[window.key]} min={0} max={window.max} unit={window.unit} disabled={!view.can_edit} onChange={(value) => patch({ [window.key]: value })} />
        </SettingRow>
      ))}
    </SettingsCard>
  );
}

/** Agent Studio in one place: the IDs the CRM calls, when research runs, the Sales Navigator extension, how long accounts stay out, and every run. */
export function AgentsSection({ me }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetSourcingSettings();
  const [testing, setTesting] = useState<{ motion: MotionSettingsMotion; label: string } | null>(null);
  const log = useRef<HTMLDivElement>(null);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="Agents & Workflows didn't load" />;
  const view = query.data;
  const onSaved = (next: SourcingSettingsView) => queryClient.setQueryData(getGetSourcingSettingsQueryKey(), next);
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Agent Studio"
        icon={<Link2 aria-hidden className="size-4 text-fg-muted" />}
        status={view.connected ? <Badge tone="success">Connected</Badge> : <Badge tone="warning">Not connected</Badge>}
        description={view.connected ? "Research can start. Results come back with the service token in Settings → Integrations." : "Paste each workflow's webhook below, and generate the service token in Settings → Integrations. Until then, runs say what's missing and nothing is sent."}
      />
      <SlotsCard view={view} onSaved={onSaved} onOpenLog={() => log.current?.scrollIntoView({ behavior: "smooth" })} />
      <ProspectingCard editable={view.can_edit} />
      {view.motions.map((motion) => (
        <MotionCard key={motion.motion} motion={motion} editable={view.can_edit} scheduleAllowed={view.schedule_allowed} onSaved={onSaved} onTest={(id, label) => setTesting({ motion: id, label })} />
      ))}
      <IntentCard />
      <SalesNavCard />
      <LinkedInSendCard />
      <LinkedInHistoryCard />
      {me.is_admin ? <WatchListCard /> : null}
      <CreditGuards />
      {me.is_admin ? <ProviderSpendCard /> : null}
      {me.is_admin ? <SourcingSourcesCard /> : null}
      <WindowsCard view={view} onSaved={onSaved} />
      <RatesCard view={view} onSaved={onSaved} />
      <PartnerSdrCard view={view} onSaved={onSaved} />
      <div ref={log} className="scroll-mt-20">
        <SettingsCard title="Run log" icon={<History aria-hidden className="size-4 text-fg-muted" />} description="Every Studio run, with what it found and what went wrong.">
          <div>
            <RunLog />
          </div>
        </SettingsCard>
      </div>
      <TestRunDialog
        motion={(testing?.motion as RunStartMotion | undefined) ?? null}
        label={testing?.label ?? ""}
        defaults={view.test_defaults}
        onClose={() => setTesting(null)}
        onStarted={() => void queryClient.invalidateQueries({ queryKey: getListSourcingRunsQueryKey() })}
      />
    </div>
  );
}
