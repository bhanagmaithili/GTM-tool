import { useQueryClient } from "@tanstack/react-query";
import { UserCog, X } from "lucide-react";
import { useState } from "react";

import { getGetPermissionsQueryKey, savePersonalPermission } from "@/shared/api/generated/access/access";
import { getGetMeQueryKey } from "@/shared/api/generated/me/me";
import type { AccessView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Select, Tag, toast } from "@/shared/ui";
import { ROLE_INFO } from "../team/roles";
import { SettingsCard } from "../ui/SettingsCard";
import { ADMIN_ROLES } from "@/shared/session/roles";

const ADMINS: string[] = [...ADMIN_ROLES];
/**
 * Admins can already do everything, so what's worth giving them is their job: reviewing (My day then leads with it), or
 * working in Partnerships, which makes Partnerships where they open (spec 46.3).
 */
const ADMIN_JOBS = ["review_sales_sourcing", "review_partner_sourcing", "partner_workspace", "marketing_admin"];

/** A permission given to, or taken from, one person on top of their role: John managing teammates, Annie approving leads. */
export function PersonalPermissions({ view, editable }: { view: AccessView; editable: boolean }) {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState("");
  const [permission, setPermission] = useState("");
  const [give, setGive] = useState(true);
  const [busy, setBusy] = useState(false);
  const labels = new Map(view.permissions.map((p) => [p.key, p.label]));
  const changed = view.people.filter((p) => Object.keys(p.personal).length > 0);
  const chosenIsAdmin = ADMINS.includes(view.people.find((p) => p.user.id === person)?.role ?? "");
  const offered = chosenIsAdmin ? view.permissions.filter((p) => ADMIN_JOBS.includes(p.key)) : view.permissions;

  const save = async (userId: string, capability: string, allowed: boolean | null) => {
    setBusy(true);
    try {
      const saved = await savePersonalPermission(userId, { capability, allowed });
      queryClient.setQueryData(getGetPermissionsQueryKey(), saved);
      await queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
      toast.success(allowed === null ? "Back to their role's setting" : allowed ? "Permission given" : "Permission taken away");
      if (allowed !== null) setPermission("");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change the permission");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard
      title="For one person"
      icon={<UserCog aria-hidden className="size-4 text-fg-muted" />}
      description="Give someone a permission their role doesn't have, or take one away. Admins can already do everything, so what to give them is a review permission (My day then leads with their review work) or Work in Partnerships, so they open there."
      readOnlyNote={editable ? undefined : "Only admins can change permissions."}
    >
      {changed.length ? (
        <ul className="divide-y divide-line-subtle">
          {changed.map((p) => (
            <li key={p.user.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
              <span className="text-fg">{p.user.name}</span>
              <Tag color={ROLE_INFO[p.role as keyof typeof ROLE_INFO]?.color ?? "gray"}>{ROLE_INFO[p.role as keyof typeof ROLE_INFO]?.label ?? p.role}</Tag>
              <span className="flex-1" />
              {Object.entries(p.personal).map(([key, allowed]) => (
                <span key={key} className="inline-flex items-center gap-1">
                  <Tag color={allowed ? "green" : "amber"}>{`${allowed ? "Can" : "Can't"}: ${labels.get(key) ?? key}`}</Tag>
                  {editable && (!ADMINS.includes(p.role) || ADMIN_JOBS.includes(key)) ? (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      disabled={busy}
                      aria-label={`Put ${labels.get(key) ?? key} back to ${p.user.name}'s role setting`}
                      onClick={() => void save(p.user.id, key, null)}
                    >
                      <X />
                    </Button>
                  ) : null}
                </span>
              ))}
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nobody has a permission of their own yet: everyone can do exactly what their role can.</p>
      )}
      {editable ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle px-4 py-3">
          <Select
            aria-label="Person"
            value={person}
            onChange={(event) => {
              setPerson(event.target.value);
              setPermission("");
              setGive(true);
            }}
            className="h-8 w-48"
          >
            <option value="">Choose someone</option>
            {view.people.map((p) => (
              <option key={p.user.id} value={p.user.id}>
                {p.user.name}
              </option>
            ))}
          </Select>
          <Select aria-label="Give or take away" value={give ? "give" : "take"} disabled={chosenIsAdmin} onChange={(event) => setGive(event.target.value === "give")} className="h-8 w-36">
            <option value="give">may also</option>
            <option value="take">may no longer</option>
          </Select>
          <Select aria-label="Permission" value={permission} onChange={(event) => setPermission(event.target.value)} className="h-8 w-56">
            <option value="">Choose a permission</option>
            {offered.map((p) => (
              <option key={p.key} value={p.key}>
                {p.label}
              </option>
            ))}
          </Select>
          <Button size="sm" disabled={!person || !permission || busy} onClick={() => void save(person, permission, give)}>
            Save
          </Button>
        </div>
      ) : null}
    </SettingsCard>
  );
}
