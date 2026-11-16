import { useQueryClient } from "@tanstack/react-query";
import { SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";

import { getGetPermissionsQueryKey, savePersonalPermission } from "@/shared/api/generated/access/access";
import { getGetMeQueryKey } from "@/shared/api/generated/me/me";
import type { AccessView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Select, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

const KEY = "marketing_admin";

/**
 * Who can open the Control panel in Marketing. The CEO has it by role; everyone else (admins and superadmins included) only by a personal grant made here.
 * Granting or removing goes through the same personal-permission write as the card below, so the access log records it, and the server refuses every
 * Control panel page and call to anyone without it.
 */
export function MarketingAdminCard({ view, editable }: { view: AccessView; editable: boolean }) {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState("");
  const [busy, setBusy] = useState(false);
  const holders = view.people.filter((p) => p.role === "ceo" || p.personal[KEY] === true);
  const others = view.people.filter((p) => p.role !== "ceo" && p.personal[KEY] !== true);

  const save = async (userId: string, allowed: boolean | null) => {
    setBusy(true);
    try {
      const saved = await savePersonalPermission(userId, { capability: KEY, allowed });
      queryClient.setQueryData(getGetPermissionsQueryKey(), saved);
      await queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
      toast.success(allowed ? "Control panel access given" : "Control panel access removed");
      setPerson("");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change the access");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard
      title="Control panel access"
      icon={<SlidersHorizontal aria-hidden className="size-4 text-fg-muted" />}
      description="Who can open the Control panel in Marketing and change the plan. The CEO has it by role. Anyone else gets it only from here, and loses it the moment you remove it: the panel then answers no access."
      readOnlyNote={editable ? undefined : "Only admins can change permissions."}
    >
      <ul className="divide-y divide-line-subtle">
        {holders.map((p) => (
          <li key={p.user.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
            <span className="text-fg">{p.user.name}</span>
            <Tag color={p.role === "ceo" ? "blue" : "green"}>{p.role === "ceo" ? "By role (CEO)" : "Personal grant"}</Tag>
            <span className="flex-1" />
            {editable && p.role !== "ceo" ? (
              <Button variant="ghost" size="sm" disabled={busy} aria-label={`Remove Control panel access from ${p.user.name}`} onClick={() => void save(p.user.id, null)}><X />Remove</Button>
            ) : null}
          </li>
        ))}
      </ul>
      {editable ? (
        <div className="flex flex-wrap items-end gap-2 px-4 py-3">
          <Select aria-label="Person to give Control panel access" value={person} onChange={(e) => setPerson(e.target.value)}>
            <option value="">Pick a person</option>
            {others.map((p) => <option key={p.user.id} value={p.user.id}>{p.user.name}</option>)}
          </Select>
          <Button variant="primary" size="sm" disabled={!person || busy} onClick={() => void save(person, true)}>Give access</Button>
        </div>
      ) : null}
    </SettingsCard>
  );
}
