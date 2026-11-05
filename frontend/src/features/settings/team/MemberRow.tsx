import { MoreHorizontal } from "lucide-react";

import type { MemberPresence } from "@/shared/api/generated/model";
import type { Role, TeamUser } from "@/shared/api/legacyTeam";
import { cn } from "@/shared/lib/cn";
import { formatDay } from "@/shared/lib/format";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuTrigger, Select, Switch, Tag, Tooltip } from "@/shared/ui";
import { PRESENCE, presenceText } from "./presence";
import { assignable, ROLE_INFO } from "./roles";
import { isAdminRole, isOwner } from "@/shared/session/roles";

export interface RowRules {
  meId: string;
  meRole: string;
  isAdmin: boolean;
  /** Admins, or roles with Manage team. */
  canManage: boolean;
}

interface Props {
  user: TeamUser;
  rules: RowRules;
  pod?: string;
  /** Shown to admins and people who manage the team. */
  presence?: MemberPresence;
  /** Counts in Sales Analytics: always for AEs and SDRs; null when the viewer can't see the roster. */
  inAnalytics: boolean | null;
  busy: boolean;
  onRole: (role: Role) => void;
  onActive: (active: boolean) => void;
  onAnalytics: (on: boolean) => void;
  onTakesNew: (on: boolean) => void;
  onDelete: () => void;
}

/** Why a row can't be changed by this viewer, or null when it can. */
function lockedBecause(user: TeamUser, rules: RowRules): string | null {
  if (user.id === rules.meId) return "Your account";
  if (!rules.canManage) return null;
  if (isOwner(user.role) && !isOwner(rules.meRole)) return "Admin-managed";
  if (isAdminRole(user.role) && !rules.isAdmin) return "Admin-managed";
  return null;
}

/** One member: who they are, their role and status, and where they count. */
export function MemberRow({ user, rules, pod, presence, inAnalytics, busy, onRole, onActive, onAnalytics, onTakesNew, onDelete }: Props) {
  const locked = lockedBecause(user, rules);
  const editable = rules.canManage && !locked;
  const alwaysCounted = user.role === "ae" || user.role === "sdr";
  return (
    <li className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 text-sm", !user.is_active && "opacity-60", busy && "animate-pulse")}>
      <div className="flex min-w-0 flex-1 basis-60 items-center gap-2.5">
        <Avatar name={user.name} />
        <div className="min-w-0">
          <p className="truncate font-medium text-fg">
            {user.name}
            {user.id === rules.meId ? <span className="font-normal text-fg-muted"> (you)</span> : null}
          </p>
          <p className="truncate text-xs text-fg-muted">{user.email}</p>
          {presence && user.is_active ? (
            <p className="flex items-center gap-1.5 text-xs text-fg-muted">
              <span aria-hidden className={cn("size-2 shrink-0 rounded-full", PRESENCE[presence.state].dot)} />
              <span className="truncate">{presenceText(presence, new Date())}</span>
            </p>
          ) : null}
        </div>
      </div>
      <div className="w-36">
        {editable && user.role !== "superadmin" && (user.role !== "ceo" || isOwner(rules.meRole)) ? (
          <Select aria-label={`${user.name}'s role`} value={user.role} disabled={busy} onChange={(event) => onRole(event.target.value as Role)} className="h-8">
            {/* A member with no role, or one this app doesn't know, shows as such instead of breaking the page. */}
            {ROLE_INFO[user.role] ? null : (
              <option value={user.role} disabled>
                {user.role ? user.role : "No role"}
              </option>
            )}
            {[...new Set<Role>([user.role, ...assignable(rules.isAdmin, isOwner(rules.meRole))])]
              .filter((role) => ROLE_INFO[role])
              .map((role) => (
                <option key={role} value={role}>
                  {ROLE_INFO[role].label}
                </option>
              ))}
          </Select>
        ) : (
          <Tooltip content={ROLE_INFO[user.role]?.does ?? user.role}>
            <span>
              <Tag color={ROLE_INFO[user.role]?.color ?? "gray"}>{ROLE_INFO[user.role]?.label ?? (user.role || "No role")}</Tag>
            </span>
          </Tooltip>
        )}
      </div>
      <span className="w-24 text-xs text-fg-muted">{pod ?? "No pod"}</span>
      <div className="flex w-32 flex-col gap-1.5 text-xs text-fg-muted">
        {alwaysCounted ? (
          <Tooltip content="Off: never suggested for a new account in the Backlog, Signals or Older accounts. What they own stays theirs.">
            <span className="flex items-center gap-2">
              <Switch label={`${user.name} takes new accounts`} checked={user.takes_new_accounts} disabled={!rules.isAdmin || !user.is_active || busy} onChange={onTakesNew} />
              New accounts
            </span>
          </Tooltip>
        ) : null}
        {inAnalytics === null ? null : (
          <Tooltip content={alwaysCounted ? "AEs and SDRs always count in Sales Analytics" : "Count their activity in Sales Analytics' rows and drill-downs"}>
            <span className="flex items-center gap-2">
              <Switch
                label={`Count ${user.name} in Sales Analytics`}
                checked={alwaysCounted || inAnalytics}
                disabled={alwaysCounted || !rules.isAdmin || !user.is_active || busy}
                onChange={onAnalytics}
              />
              Analytics
            </span>
          </Tooltip>
        )}
      </div>
      <span className="w-28 text-xs text-fg-muted">
        {user.is_active ? <Tag color="green">Active</Tag> : <Tag>Deactivated</Tag>}
        <span className="mt-0.5 block">Joined {formatDay(user.created_at.slice(0, 10))}</span>
      </span>
      <div className="flex w-28 justify-end">
        {locked ? (
          <span className="text-xs text-fg-subtle">{locked}</span>
        ) : editable ? (
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="ghost" aria-label={`Actions for ${user.name}`} disabled={busy}>
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent align="end">
              <MenuItem onSelect={() => onActive(!user.is_active)}>{user.is_active ? "Deactivate" : "Reactivate"}</MenuItem>
              {rules.isAdmin ? (
                <MenuItem onSelect={onDelete} className="text-danger">
                  Delete permanently
                </MenuItem>
              ) : null}
            </MenuContent>
          </Menu>
        ) : null}
      </div>
    </li>
  );
}
