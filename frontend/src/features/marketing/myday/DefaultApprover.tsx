import { useState } from "react";

import { useGetApprovalSettings, usePutApprovalSettings } from "@/shared/api/generated/tasks/tasks";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Card, Select, toast } from "@/shared/ui";

const MINUTE = 60_000;

/** Admins only: who the task form offers as the approver until a person picks someone else. */
export function DefaultApprover() {
  const settings = useGetApprovalSettings({ query: { staleTime: MINUTE } });
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } }).data;
  const save = usePutApprovalSettings();
  const [busy, setBusy] = useState(false);
  const change = async (id: string) => {
    setBusy(true);
    try {
      await save.mutateAsync({ data: { default_approver_id: id || null } });
      await settings.refetch();
      toast.success("Default approver saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "It wasn't saved");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">Default approver</div>
          <div className="text-xs text-fg-muted">Offered on every new Marketing task as "Approved by". People can pick someone else.</div>
        </div>
        <Select aria-label="Default approver" disabled={busy} value={settings.data?.chosen ? (settings.data.default_approver?.id ?? "") : ""} onChange={(event) => void change(event.target.value)} className="w-full sm:w-56">
          <option value="">{settings.data?.default_approver ? `${settings.data.default_approver.name} (default)` : "Nobody"}</option>
          {team?.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Select>
      </div>
    </Card>
  );
}
