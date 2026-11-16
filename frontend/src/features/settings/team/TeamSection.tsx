import { useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetTeamPresence } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { listPods } from "@/shared/api/legacyDashboard";
import { analyticsRoster, deleteUser, listActiveUsers, listUsers, setAnalyticsRoster, updateUser, type Role, type TeamUser } from "@/shared/api/legacyTeam";
import { Button, Card, EmptyState, ErrorState, SearchInput, Segmented, SelectChip, Skeleton, toast } from "@/shared/ui";
import { NeverLogCard } from "@/features/settings/mailboxes/NeverLogCard";
import { TeamMailboxesCard } from "@/features/settings/mailboxes/TeamMailboxesCard";
import type { SectionProps } from "../sectionProps";
import { AddMemberDialog } from "./AddMemberDialog";
import { MemberRow } from "./MemberRow";
import { PRESENCE, type PresenceState } from "./presence";
import { ROLE_INFO } from "./roles";
import { ADMIN_ROLES, isOwner } from "@/shared/session/roles";

const ROLE_FILTERS = [
  { value: "", label: "All roles" },
  ...(["ceo", "admin", "sales_head", "ae", "sdr", "marketing_head", "marketing", "agency", "finance"] as const).map((role) => ({ value: role, label: ROLE_INFO[role].label })),
];

/** The team: who's on it, what they can do, and who counts in Sales Analytics. Managers change roles and status here. */
export function TeamSection({ me, canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const isAdmin = me.is_admin && !me.view_only;
  // "See team mailboxes" is its own permission (the server checks it), apart from managing teammates.
  const seesMailboxes = me.is_admin || me.capabilities.includes("view_team_mailboxes");
  const users = useQuery({ queryKey: ["settings-team", canEdit], queryFn: canEdit ? listUsers : listActiveUsers });
  const roster = useQuery({ queryKey: ["settings-analytics-roster"], queryFn: analyticsRoster, enabled: isAdmin });
  const pods = useQuery({ queryKey: ["settings-pods"], queryFn: listPods, staleTime: 5 * 60_000 });
  // Who's in the CRM right now: for admins and people who manage the team.
  const seesPresence = me.is_admin || me.capabilities.includes("manage_users");
  const presence = useGetTeamPresence({ query: { enabled: seesPresence, refetchInterval: 30_000, retry: false } });
  const [online, setOnline] = useState("");
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState<"active" | "deactivated" | "all">("active");
  const [busy, setBusy] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  if (users.isLoading) return <Skeleton className="h-96" />;
  if (users.error || !users.data) return <ErrorState title="Couldn't load the team" />;
  const all = users.data;
  const presenceOf = new Map((presence.data ?? []).map((p) => [p.user_id, p] as const));
  const presenceCount = (state: PresenceState) => (presence.data ?? []).filter((p) => p.state === state).length;
  const podOf = new Map((pods.data ?? []).flatMap((pod) => pod.rep_ids.map((id) => [id, pod.label] as const)));
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all
    .filter((user) => (status === "all" ? true : status === "active" ? user.is_active : !user.is_active))
    .filter((user) => !role || user.role === role || (role === "admin" && isOwner(user.role)))
    .filter((user) => words.every((word) => `${user.name} ${user.email}`.toLowerCase().includes(word)))
    .filter((user) => !online || presenceOf.get(user.id)?.state === online || (online === "inactive" && presenceOf.get(user.id)?.state === "never"))
    .sort((a, b) => Number(b.is_active) - Number(a.is_active) || a.name.localeCompare(b.name));
  const count = (roles: Role[]) => all.filter((user) => user.is_active && roles.includes(user.role)).length;
  const inRoster = new Set(roster.data?.user_ids ?? []);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["settings-team"] });
    // The pickers everywhere read the team list too.
    void queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).includes("/team/members") });
  };
  const act = async (user: TeamUser, work: () => Promise<unknown>, done: string) => {
    setBusy(user.id);
    try {
      await work();
      toast.success(done);
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
    } finally {
      setBusy(null);
    }
  };
  const toggleAnalytics = (user: TeamUser, on: boolean) =>
    act(
      user,
      async () => {
        const next = on ? [...inRoster, user.id] : [...inRoster].filter((id) => id !== user.id);
        queryClient.setQueryData(["settings-analytics-roster"], await setAnalyticsRoster(next));
      },
      on ? `${user.name} now counts in Sales Analytics` : `${user.name} no longer counts in Sales Analytics`,
    );

  return (
    <div className="flex flex-col gap-4">
      <section aria-label="Team size" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: "Active members", value: all.filter((user) => user.is_active).length },
          { label: "Admins", value: count([...ADMIN_ROLES] as Role[]) },
          { label: "AEs", value: count(["ae"]) },
          { label: "SDRs", value: count(["sdr"]) },
          { label: "Marketing", value: count(["marketing"]) },
          { label: "Deactivated", value: all.filter((user) => !user.is_active).length },
        ].map((tile) => (
          <div key={tile.label} className="rounded-lg border border-line px-3.5 py-3">
            <p className="text-xs text-fg-muted">{tile.label}</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-fg tabular-nums">{tile.value}</p>
          </div>
        ))}
      </section>
      {presence.data ? (
        <section aria-label="Who's in the CRM" className="flex flex-wrap items-center gap-x-5 gap-y-1.5 rounded-lg border border-line px-4 py-2.5 text-sm">
          <span className="font-medium text-fg">Right now</span>
          {(["active", "idle", "inactive"] as const).map((state) => (
            <span key={state} className="flex items-center gap-1.5 text-fg-muted">
              <span aria-hidden className={`size-2 rounded-full ${PRESENCE[state].dot}`} />
              <span className="font-medium text-fg tabular-nums">{presenceCount(state) + (state === "inactive" ? presenceCount("never") : 0)}</span>
              {state === "active" ? "active" : state === "idle" ? "idle, app open" : "not in the app"}
            </span>
          ))}
          <span className="text-xs text-fg-subtle sm:ml-auto">Idle means the app is open but nothing was done for 5 minutes.</span>
        </section>
      ) : null}
      <Card className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 border-b border-line-subtle px-4 py-2.5">
          <h2 className="mr-auto flex items-center gap-2 text-sm font-medium text-fg">
            <Users aria-hidden className="size-4 text-fg-muted" /> Members
          </h2>
          <SearchInput value={query} onChange={setQuery} placeholder="Find by name or email" aria-label="Find a member" className="w-56" />
          <SelectChip label="Role" options={ROLE_FILTERS} value={role} onChange={setRole} />
          {presence.data ? (
            <SelectChip
              label="Presence"
              options={[
                { value: "", label: "Anyone" },
                { value: "active", label: "Active now" },
                { value: "idle", label: "Idle" },
                { value: "inactive", label: "Not in the app" },
              ]}
              value={online}
              onChange={setOnline}
            />
          ) : null}
          {canEdit ? (
            <Segmented
              label="Status"
              options={[
                { value: "active", label: "Active" },
                { value: "deactivated", label: "Deactivated" },
                { value: "all", label: "All" },
              ]}
              value={status}
              onChange={setStatus}
            />
          ) : null}
          {canEdit ? (
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <UserPlus /> Add member
            </Button>
          ) : null}
        </div>
        {shown.length ? (
          <ul className="divide-y divide-line-subtle">
            {shown.map((user) => (
              <MemberRow
                key={user.id}
                user={user}
                rules={{ meId: me.id, meRole: me.role, isAdmin, canManage: canEdit }}
                pod={podOf.get(user.id)}
                presence={presenceOf.get(user.id)}
                inAnalytics={isAdmin && roster.data ? inRoster.has(user.id) : null}
                busy={busy === user.id}
                onRole={(next) => void act(user, () => updateUser(user.id, { role: next }), `${user.name} is now ${ROLE_INFO[next].label}`)}
                onActive={(active) => void act(user, () => updateUser(user.id, { is_active: active }), active ? `${user.name} is active again` : `${user.name} is deactivated`)}
                onAnalytics={(on) => void toggleAnalytics(user, on)}
                onTakesNew={(on) =>
                  void act(user, () => updateUser(user.id, { takes_new_accounts: on }), on ? `${user.name} takes new accounts again` : `${user.name} won't be suggested for new accounts`)
                }
                onDelete={() => {
                  if (window.confirm(`Delete ${user.name} permanently? If records still point at them, deactivate them instead.`)) {
                    void act(user, () => deleteUser(user.id), `${user.name} was deleted`);
                  }
                }}
              />
            ))}
          </ul>
        ) : (
          <EmptyState title="Nobody matches" description="Try another name, role or status." />
        )}
        <p className="border-t border-line-subtle px-4 py-2.5 text-xs text-fg-muted">
          {canEdit
            ? "New members sign in with Google using the email you add. What each role can do beyond the open team rules is under "
            : "Only admins and roles with Manage team can change members. What each role can do is under "}
          <Link to="/settings/permissions" className="text-fg underline-offset-2 hover:underline">
            Roles & permissions
          </Link>
          .
        </p>
      </Card>
      {seesMailboxes ? <TeamMailboxesCard /> : null}
      {/* The card asks the server whether this person keeps the list for everyone; viewing as someone changes nothing. */}
      <NeverLogCard everyone canEdit={!me.view_only} />
      {adding ? <AddMemberDialog isAdmin={isAdmin} onClose={() => setAdding(false)} onAdded={refresh} /> : null}
    </div>
  );
}
