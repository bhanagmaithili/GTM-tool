import { useQueryClient } from "@tanstack/react-query";
import { Eye, Plus } from "lucide-react";
import { useState } from "react";

import {
  addLinkedinWatchProfile, archiveLinkedinWatchProfile, editLinkedinWatchProfile, getGetLinkedinWatchListQueryKey, setLinkedinWatchClassify, setLinkedinWatchReader, useGetLinkedinWatchList,
} from "@/shared/api/generated/linkedin-watch/linkedin-watch";
import type { WatchList, WatchProfileIn, WatchProfileView } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Badge, Button, ErrorState, Select, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { TestModeCard } from "./TestModeCard";
import { WatchProfileDialog } from "./WatchProfileDialog";

function Checked({ profile }: { profile: WatchProfileView }) {
  if (!profile.last_checked_at) return <span className="text-fg-subtle">Not read yet</span>;
  const ok = !profile.last_status || profile.last_status === "ok";
  return (
    <span className={ok ? "text-fg-muted" : "text-warning"}>
      {formatRelative(profile.last_checked_at)}
      {ok ? "" : ` · ${profile.last_status}`}
    </span>
  );
}

/** The LinkedIn watch list (spec 47.8): who Watchtower reads, from whose LinkedIn, and what changed. Admins only, on Agents & Workflows. */
export function WatchListCard() {
  const queryClient = useQueryClient();
  const query = useGetLinkedinWatchList();
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const [editing, setEditing] = useState<WatchProfileView | "new" | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  if (query.isLoading) return <Skeleton className="h-80" />;
  if (query.error || !query.data) return <ErrorState title="The watch list didn't load" description={isApiError(query.error) ? query.error.message : undefined} />;
  const view = query.data;
  const run = async (key: string, work: () => Promise<WatchList>) => {
    setBusy(key);
    try {
      queryClient.setQueryData(getGetLinkedinWatchListQueryKey(), await work());
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
      throw error;
    } finally {
      setBusy(null);
    }
  };
  const current = view.profiles.filter((profile) => !profile.archived);
  const archived = view.profiles.filter((profile) => profile.archived);
  const room = view.active < view.max_active;
  const save = (body: WatchProfileIn) =>
    run("dialog", () => (editing && editing !== "new" ? editLinkedinWatchProfile(editing.id, body) : addLinkedinWatchProfile(body))).then(() => undefined);
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="LinkedIn watch list"
        tour="linkedin-watch-list"
        icon={<Eye aria-hidden className="size-4 text-fg-muted" />}
        status={<Badge tone={room ? "neutral" : "warning"}>{`${view.active} of ${view.max_active} active`}</Badge>}
        description="The competitors and influencers Watchtower reads on LinkedIn: the posts they comment on come into the CRM. Watchtower uses the list as it is at its next read."
        actions={
          <Button size="sm" variant="secondary" onClick={() => setEditing("new")}>
            <Plus aria-hidden /> Add profile
          </Button>
        }
      >
        <SettingRow
          label="Read from this person's LinkedIn"
          description={
            view.reader_stale
              ? `Their Watchtower hasn't reported ${view.reader_last_report_at ? `since ${formatRelative(view.reader_last_report_at)}` : "yet"}. It needs Watchtower 0.3.5 open in their Chrome.`
              : "Only their Watchtower reads the list. Everyone else's gets nothing."
          }
        >
          <Select
            aria-label="Read from this person's LinkedIn"
            value={view.reader?.id ?? ""}
            disabled={busy !== null}
            className="w-52"
            onChange={(event) => void run("reader", () => setLinkedinWatchReader({ user_id: event.target.value })).catch(() => undefined)}
          >
            {view.reader ? null : <option value="">Nobody yet</option>}
            {(team ?? []).map((member) => (
              <option key={member.id} value={member.id}>
                {member.name}
              </option>
            ))}
          </Select>
        </SettingRow>
        <SettingRow
          label="Sort new posts with the Intent Tracking Agent"
          description={
            view.classify_on
              ? `${view.posts_waiting} post${view.posts_waiting === 1 ? "" : "s"} waiting${view.posts_stuck ? `, ${view.posts_stuck} the agent failed on five times (kept, not sent again)` : ""}.${view.classify_error ? ` Last problem: ${view.classify_error}` : ""}`
              : "Off. Sorting spends Studio credits, so it starts only when you switch it on. Posts are stored either way."
          }
        >
          <Switch checked={view.classify_on} disabled={busy !== null} label="Sort new posts" onChange={(on) => void run("classify", () => setLinkedinWatchClassify({ on })).catch(() => undefined)} />
        </SettingRow>
        <div className="min-w-0 overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                {["Profile", "Type", "Last read", "Posts (7 days)", "Active", ""].map((label) => (
                  <th key={label} scope="col" className="px-3 py-2 font-normal whitespace-nowrap first:pl-4">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {current.map((profile) => (
                <tr key={profile.id}>
                  <td className="max-w-56 py-2 pr-3 pl-4">
                    <a href={profile.profile_url} target="_blank" rel="noreferrer noopener" className="block truncate font-medium text-fg hover:underline">
                      {profile.name}
                    </a>
                    {profile.company || profile.notes ? (
                      <span className="block truncate text-xs text-fg-muted">{[profile.company, profile.notes].filter(Boolean).join(" · ")}</span>
                    ) : null}
                  </td>
                  <td className="px-3 py-2">
                    <Tag color={profile.type === "competitor" ? "red" : "blue"}>{profile.type === "competitor" ? "Competitor" : "Influencer"}</Tag>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <Checked profile={profile} />
                  </td>
                  <td className="px-3 py-2 tabular-nums">{profile.posts_7d}</td>
                  <td className="px-3 py-2">
                    <Switch
                      checked={profile.active}
                      disabled={busy !== null || (!profile.active && !room)}
                      label={`${profile.active ? "Pause" : "Resume"} ${profile.name}`}
                      onChange={(active) => void run(profile.id, () => editLinkedinWatchProfile(profile.id, { active })).catch(() => undefined)}
                    />
                  </td>
                  <td className="py-2 pr-4 pl-3 whitespace-nowrap">
                    <Button size="xs" variant="ghost" onClick={() => setEditing(profile)}>
                      Edit
                    </Button>
                    <Button size="xs" variant="ghost" disabled={busy !== null} onClick={() => void run(profile.id, () => archiveLinkedinWatchProfile(profile.id)).catch(() => undefined)}>
                      Remove
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {archived.length ? <p className="px-4 pb-3 text-xs text-fg-muted">
            Removed, with the posts they found kept: {archived.map((profile) => profile.name).join(", ")}. Add the same address again to bring one back.
          </p> : null}
      </SettingsCard>
      <SettingsCard title="History" tour="linkedin-watch-history" description="Every change to the watch list, newest first.">
        <ul className="divide-y divide-line-subtle text-sm">
          {view.history.map((event, index) => (
            <li key={index} className="flex flex-wrap justify-between gap-2 px-4 py-2">
              <span className="text-fg">{`${event.who} ${event.said}`}</span>
              <span className="text-xs text-fg-muted">{formatRelative(event.at)}</span>
            </li>
          ))}
        </ul>
      </SettingsCard>
      <TestModeCard view={view} />
      {editing ? <WatchProfileDialog profile={editing === "new" ? null : editing} canActivate={room} onClose={() => setEditing(null)} onSave={save} /> : null}
    </div>
  );
}
