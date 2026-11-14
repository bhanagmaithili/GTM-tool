import { useQueryClient } from "@tanstack/react-query";
import { History } from "lucide-react";
import { useState } from "react";

import {
  clearLinkedinHistoryTests, confirmLinkedinOptOut, dismissLinkedinOptOut, getLinkedinHistoryQueryKey, requestLinkedinHistory, switchLinkedinHistory, useLinkedinHistory,
} from "@/shared/api/generated/linkedin-history/linkedin-history";
import type { HistoryOverview, HistoryRep } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { historyStatus } from "./historyStatus";

/** LinkedIn history import (spec 48.3): an admin sees everyone and the switch; a rep sees their own. ``mineOnly``: just this person's row. */
export function LinkedInHistoryCard({ mineOnly }: { mineOnly?: string }) {
  const queryClient = useQueryClient();
  const query = useLinkedinHistory();
  const [busy, setBusy] = useState<string | null>(null);
  const view = query.data;

  const run = async (key: string, work: () => Promise<HistoryOverview | void>, done?: string) => {
    setBusy(key);
    try {
      const next = await work();
      if (next) queryClient.setQueryData(getLinkedinHistoryQueryKey(), next);
      else await queryClient.invalidateQueries({ queryKey: getLinkedinHistoryQueryKey() });
      if (done) toast.success(done);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(null);
    }
  };

  if (query.isLoading) return <Skeleton className="h-40" />;
  if (query.isError || !view) return <ErrorState title="LinkedIn history didn't load" />;
  const ask = (rep: HistoryRep, test: boolean) =>
    run(`${rep.user.id}:${test}`, () => requestLinkedinHistory(rep.user.id, { test }), test ? "Test import requested" : "Import requested: Watchtower starts it in working hours");

  return (
    <SettingsCard
      title="LinkedIn history"
      icon={<History aria-hidden className="size-4" />}
      tour="linkedin-history"
      description="Watchtower reads the LinkedIn conversations you open and scroll yourself, and keeps only those with people already in the CRM, on their activity. It does not scroll LinkedIn for you (since Watchtower 0.4.15), so older conversations are read as you scroll to them. Nothing else is stored, and it creates no tasks or drafts."
      status={view.enabled ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}
    >
      {view.can_manage && !mineOnly ? (
        <SettingRow label="Import LinkedIn history" description="Off until you switch it on. Then you or each rep asks for an import.">
          <Switch label="Import LinkedIn history" checked={view.enabled} disabled={busy !== null} onChange={(enabled) => void run("switch", () => switchLinkedinHistory({ enabled }))} />
        </SettingRow>
      ) : null}
      <ul className="divide-y divide-line-subtle">
        {view.reps.filter((rep) => !mineOnly || rep.user.id === mineOnly).map((rep) => {
          const open = rep.last && ["requested", "running", "paused", "stopped"].includes(rep.last.status);
          return (
            <li key={rep.user.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5" data-tour="linkedin-history-rep">
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-fg">{rep.user.name}</span>
                <span className="block text-xs text-fg-muted">
                  {historyStatus(rep.last)}
                  {rep.last?.last_at ? ` · ${formatRelative(rep.last.last_at)}` : ""}
                </span>
              </span>
              {rep.test_items ? (
                <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void run(`${rep.user.id}:clear`, () => clearLinkedinHistoryTests(rep.user.id), "Test results cleared")}>
                  Clear test results ({rep.test_items})
                </Button>
              ) : null}
              {view.enabled && !open ? (
                <>
                  <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void ask(rep, true)}>
                    Test import
                  </Button>
                  <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void ask(rep, false)}>
                    Import history
                  </Button>
                </>
              ) : null}
            </li>
          );
        })}
      </ul>
      {view.opt_outs.length ? (
        <div className="border-t border-line-subtle px-4 py-3" data-tour="linkedin-history-optouts">
          <h3 className="text-sm font-medium text-fg">Possible opt-outs</h3>
          <p className="text-xs text-fg-muted">From past LinkedIn messages. Nothing changes until you confirm one.</p>
          <ul className="mt-2 flex flex-col gap-2">
            {view.opt_outs.map((item) => (
              <li key={item.prospect.id} className="flex flex-wrap items-center gap-2 rounded-md bg-surface-raised px-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="font-medium text-fg">{item.prospect.name}</span>
                  {item.account ? <span className="text-fg-muted"> · {item.account}</span> : null}
                  {item.text ? <span className="block text-xs break-words text-fg-muted">“{item.text}”</span> : null}
                </span>
                <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void run(`${item.prospect.id}:yes`, () => confirmLinkedinOptOut(item.prospect.id), `${item.prospect.name} is now do not contact`)}>
                  Confirm: do not contact
                </Button>
                <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void run(`${item.prospect.id}:no`, () => dismissLinkedinOptOut(item.prospect.id))}>
                  Dismiss
                </Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </SettingsCard>
  );
}
