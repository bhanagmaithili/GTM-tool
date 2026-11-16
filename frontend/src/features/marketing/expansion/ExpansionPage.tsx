import { useQueryClient } from "@tanstack/react-query";
import { Plus, Sprout } from "lucide-react";
import { useState } from "react";

import {
  getGetExpansionSettingsQueryKey,
  getListExpansionMilestonesQueryKey,
  getListExpansionPlaysQueryKey,
  useChangeExpansionSettings,
  useGetExpansionSettings,
  useListExpansionMilestones,
  useListExpansionPlays,
  useSyncExpansionCustomers,
} from "@/shared/api/generated/expansion/expansion";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { kindLabel, PLAY_STATUS } from "./expansion";
import { NewMilestoneDialog } from "./NewMilestoneDialog";
import { PlayDetail } from "./PlayDetail";

const FILTERS = [
  { value: "proposed", label: "To decide" },
  { value: "all", label: "All" },
  { value: "accepted", label: "Accepted" },
  { value: "declined", label: "Declined" },
] as const;

/** Expansion: the play card each customer go-live raises, and the milestones (go-live, milestone, renewal) kept on customer accounts. Nothing is sent and no deal changes. */
export function ExpansionPage() {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("proposed");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const plays = useListExpansionPlays(filter === "all" ? {} : { status: filter }, { query: { staleTime: 30_000 } });
  const milestones = useListExpansionMilestones({}, { query: { staleTime: 30_000 } });
  const settings = useGetExpansionSettings({ query: { staleTime: 60_000 } });
  const sync = useSyncExpansionCustomers();
  const flip = useChangeExpansionSettings();
  const admin = Boolean(me?.is_admin) && !me?.view_only;

  const refresh = () => {
    for (const key of [getListExpansionPlaysQueryKey(), getListExpansionMilestonesQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const look = async () => {
    try {
      const result = await sync.mutateAsync();
      toast.success(result.milestones_added ? `${result.milestones_added} new go-live${result.milestones_added === 1 ? "" : "s"} found` : "No new customers to add");
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't run");
    }
  };
  const toggle = async (auto_sync: boolean) => {
    try {
      await flip.mutateAsync({ data: { auto_sync } });
      await queryClient.invalidateQueries({ queryKey: getGetExpansionSettingsQueryKey() });
      toast.success(auto_sync ? "The daily look is on" : "The daily look is off");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Sprout />
          </IconMark>
        }
        title="Expansion"
        description="When a customer goes live we raise a play card to accept or decline. Milestones and renewals are kept on the customer. Nothing is sent."
        actions={
          <span className="flex flex-wrap gap-2">
            <Button size="sm" loading={sync.isPending} onClick={() => void look()}>
              Check for new customers
            </Button>
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add a milestone
            </Button>
          </span>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {admin && settings.data ? (
          <label className="flex items-center gap-2 rounded-lg border border-border bg-surface px-4 py-3 text-sm">
            <input type="checkbox" className="accent-brand" checked={settings.data.auto_sync} disabled={flip.isPending} onChange={(event) => void toggle(event.target.checked)} />
            Look at Closed Won deals every day and add the go-lives that are missing
          </label>
        ) : null}
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {plays.isLoading ? (
          <Skeleton className="h-40" />
        ) : plays.error || !plays.data ? (
          <ErrorState title="Couldn't load the play cards" />
        ) : plays.data.length === 0 ? (
          <EmptyState title="No play cards here" description="A go-live on a customer raises one. Add a go-live, or check for new customers." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {plays.data.map((play) => {
              const status = PLAY_STATUS[play.status] ?? { label: play.status, color: "gray" as const };
              return (
                <li key={play.id}>
                  <button type="button" onClick={() => setOpen(play.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{play.account.name}</span>
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm text-fg-muted">
                      {play.title} · {kindLabel(play.milestone.kind)} {play.milestone.happened_on ? formatDate(play.milestone.happened_on) : ""}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        <section aria-label="Milestones" className="rounded-lg border border-border bg-surface">
          <h2 className="px-4 pt-3 text-sm font-medium">Milestones on customers</h2>
          {milestones.data && milestones.data.length > 0 ? (
            <ul className="flex flex-col divide-y divide-line-subtle">
              {milestones.data.map((milestone) => (
                <li key={milestone.id} className="flex flex-col gap-0.5 px-4 py-3 text-sm">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{milestone.account.name}</span>
                    <Tag color="gray">{kindLabel(milestone.kind)}</Tag>
                    {milestone.source === "closed_won" ? <Tag color="blue">From a Closed Won deal</Tag> : null}
                  </span>
                  <span className="text-fg-muted">
                    {milestone.title}
                    {milestone.happened_on ? ` · ${formatDate(milestone.happened_on)}` : ""}
                    {milestone.due_on ? ` · due ${formatDate(milestone.due_on)}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-fg-muted">No milestones yet.</p>
          )}
        </section>
      </div>
      {adding ? (
        <NewMilestoneDialog
          onClose={() => setAdding(false)}
          onMade={() => {
            setAdding(false);
            refresh();
          }}
        />
      ) : null}
      {open ? <PlayDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default ExpansionPage;
