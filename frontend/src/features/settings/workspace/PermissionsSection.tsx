import { useQueryClient } from "@tanstack/react-query";
import { Eye, ShieldCheck } from "lucide-react";
import { Fragment } from "react";

import { getGetPermissionsQueryKey, saveRolePermissions, useGetPermissions } from "@/shared/api/generated/access/access";
import { getGetMeQueryKey } from "@/shared/api/generated/me/me";
import type { PermissionInfo } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { ROLE_INFO } from "../team/roles";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { PersonalPermissions } from "./PersonalPermissions";
import { OPT_IN } from "@/shared/session/me";

const ROLES = ["ae", "sdr", "marketing"] as const;
type Roles = Record<string, string[]>;

const OPEN = [
  "Everyone on the team (AEs, SDRs and marketing) sees every account, prospect and deal.",
  "Anyone on the team can edit or delete meetings, delete prospects and complete a teammate's sequence tasks.",
  "Everyone on the team can change the shared Outreach AI prompts and step templates.",
  "Agency members don't sign in: they're the owners of the prospects an outside partner works, so the team can track them.",
];

/** Only what changed, role by role: the server merges it into what's stored. */
function changes(saved: Roles, draft: Roles): Record<string, Record<string, boolean>> {
  const out: Record<string, Record<string, boolean>> = {};
  for (const role of ROLES) {
    const before = new Set(saved[role] ?? []);
    const after = new Set(draft[role] ?? []);
    for (const key of new Set([...before, ...after])) {
      if (before.has(key) !== after.has(key)) out[role] = { ...out[role], [key]: after.has(key) };
    }
  }
  return out;
}

function grouped(permissions: PermissionInfo[]): [string, PermissionInfo[]][] {
  const groups = new Map<string, PermissionInfo[]>();
  for (const permission of permissions) groups.set(permission.group, [...(groups.get(permission.group) ?? []), permission]);
  return [...groups];
}

/** What each role may do, and what one person may do on top of their role; admins can do everything. */
export function PermissionsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetPermissions();
  const { draft, patch, dirty, discard, commit } = useDraft<Roles>(query.data?.roles);
  if (query.isLoading || !draft || !query.data) return query.error ? <ErrorState title="Couldn't load the permissions" /> : <Skeleton className="h-80" />;

  const view = query.data;
  const editable = canEdit && view.can_edit;
  const headcount = (role: string) => view.people.filter((person) => person.role === role).length;
  const toggle = (role: string, key: string, on: boolean) => {
    const current = draft[role] ?? [];
    patch({ [role]: on ? [...current, key] : current.filter((k) => k !== key) });
  };
  const onSave = async () => {
    try {
      const saved = await saveRolePermissions({ roles: changes(view.roles, draft) });
      commit(saved.roles);
      queryClient.setQueryData(getGetPermissionsQueryKey(), saved);
      // What people can do is part of who they are to the app.
      await queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
      toast.success("Permissions saved", { description: "They apply the next time each person opens a page." });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the permissions");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="What each role can do"
        icon={<ShieldCheck aria-hidden className="size-4 text-fg-muted" />}
        description="Admins can do everything except work in Partnerships, which is given person by person. Switch on what the other roles may do as well. Every change goes in the access log."
        save={{ dirty, onSave: () => void onSave(), onDiscard: discard, label: "Save permissions" }}
        readOnlyNote={editable ? undefined : "Only admins can change permissions."}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
                <th className="px-4 py-2 font-medium">Permission</th>
                <th className="px-2 py-2 text-center font-medium">
                  <Tag color={ROLE_INFO.admin.color}>Admin</Tag>
                </th>
                {ROLES.map((role) => (
                  <th key={role} className="px-2 py-2 text-center font-medium">
                    <Tag color={ROLE_INFO[role].color}>{ROLE_INFO[role].label}</Tag>
                    <span className="mt-0.5 block font-normal text-fg-subtle">{`${headcount(role)} active`}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {grouped(view.permissions).map(([group, permissions]) => (
                <Fragment key={group}>
                  <tr>
                    <th colSpan={ROLES.length + 2} className="bg-surface-raised px-4 py-1.5 text-left text-xs font-medium text-fg-muted">
                      {group}
                    </th>
                  </tr>
                  {permissions.map((permission) => (
                    <tr key={permission.key}>
                      <td className="px-4 py-2.5">
                        <p className="text-fg">{permission.label}</p>
                        <p className="text-xs text-fg-muted">{permission.does}</p>
                      </td>
                      <td className="px-2 py-2.5 text-center">
                        {/* An opt-in permission isn't an admin's by role: it's given person by person, below. */}
                        <Switch checked={!OPT_IN.includes(permission.key)} disabled label={`Admins: ${permission.label}`} onChange={() => undefined} />
                      </td>
                      {ROLES.map((role) => (
                        <td key={role} className="px-2 py-2.5 text-center">
                          <Switch
                            checked={(draft[role] ?? []).includes(permission.key)}
                            disabled={!editable}
                            label={`${ROLE_INFO[role].label}: ${permission.label}`}
                            onChange={(on) => toggle(role, permission.key, on)}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </SettingsCard>
      <PersonalPermissions view={view} editable={editable} />
      <SettingsCard
        title="How the team works"
        icon={<Eye aria-hidden className="size-4 text-fg-muted" />}
        description="These hold for every role and aren't switches."
      >
        <ul className="flex list-disc flex-col gap-1 py-3 pr-4 pl-9 text-sm text-fg">
          {OPEN.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </SettingsCard>
    </div>
  );
}
