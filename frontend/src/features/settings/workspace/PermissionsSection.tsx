import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, ShieldCheck } from "lucide-react";

import { getGetMeQueryKey } from "@/shared/api/generated/me/me";
import { isApiError } from "@/shared/api/http";
import { rolePowers, setRolePowers, type Power, type RolePowers } from "@/shared/api/legacySettings";
import { listActiveUsers } from "@/shared/api/legacyTeam";
import { ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { ROLE_INFO } from "../team/roles";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const ROLES = ["ae", "sdr", "marketing", "agency"] as const;

const POWERS: { key: Power; label: string; does: string }[] = [
  { key: "prospect_migration", label: "Import prospects", does: "Upload a spreadsheet or CSV of prospects and map its columns." },
  { key: "run_pre_meeting_intel", label: "Run meeting prep", does: "Generate a meeting's research, pre-brief and demo strategy on demand." },
  { key: "manage_reports", label: "Manage pod reports", does: "Preview, send and schedule the US and India pod call reports." },
  { key: "manage_team", label: "Manage the team", does: "Add teammates and change their role or whether they're active. Only admins delete or make admins." },
  { key: "crm_import", label: "Replace deals from ClickUp", does: "Overwrite the deal pipeline from the ClickUp Sales CRM board. Rarely needed." },
];

const OPEN = [
  "Everyone sees every account, prospect and deal.",
  "Anyone can edit or delete meetings, delete prospects and complete a teammate's sequence tasks.",
  "Everyone can change the shared Outreach AI prompts and step templates.",
];

/** What each role may do on top of the open team rules; admins can do everything. */
export function PermissionsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const powers = useQuery({ queryKey: ["settings-role-powers"], queryFn: rolePowers });
  const people = useQuery({ queryKey: ["settings-team-active"], queryFn: listActiveUsers, staleTime: 60_000 });
  const { draft, patch, dirty, discard, commit } = useDraft<RolePowers>(powers.data);
  if (powers.isLoading || !draft) return powers.error ? <ErrorState title="Couldn't load the permissions" /> : <Skeleton className="h-80" />;

  const headcount = (role: string) => (people.data ?? []).filter((user) => user.role === role).length;
  const toggle = (role: (typeof ROLES)[number], power: Power, on: boolean) => patch({ [role]: { ...draft[role], [power]: on } });
  const onSave = async () => {
    try {
      const saved = await setRolePowers(draft);
      commit(saved);
      queryClient.setQueryData(["settings-role-powers"], saved);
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
        description="Admins can do everything. Switch on what the other roles may do as well."
        save={{ dirty, onSave: () => void onSave(), onDiscard: discard, label: "Save permissions" }}
        readOnlyNote={canEdit ? undefined : "Only admins can change permissions."}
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
                    <span className="mt-0.5 block font-normal text-fg-subtle">{people.data ? `${headcount(role)} active` : " "}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {POWERS.map((power) => (
                <tr key={power.key}>
                  <td className="px-4 py-2.5">
                    <p className="text-fg">{power.label}</p>
                    <p className="text-xs text-fg-muted">{power.does}</p>
                  </td>
                  <td className="px-2 py-2.5 text-center">
                    <Switch checked disabled label={`Admins: ${power.label}`} onChange={() => undefined} />
                  </td>
                  {ROLES.map((role) => (
                    <td key={role} className="px-2 py-2.5 text-center">
                      <Switch
                        checked={Boolean(draft[role]?.[power.key])}
                        disabled={!canEdit}
                        label={`${ROLE_INFO[role].label}: ${power.label}`}
                        onChange={(on) => toggle(role, power.key, on)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SettingsCard>
      <SettingsCard
        title="Open to the whole team"
        icon={<Eye aria-hidden className="size-4 text-fg-muted" />}
        description="The team works in the open; these hold for every role and aren't switches."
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
