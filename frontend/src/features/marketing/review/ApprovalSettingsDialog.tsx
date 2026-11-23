import { useQueryClient } from "@tanstack/react-query";

import { getGetContentApprovalSettingsQueryKey, useGetContentApprovalSettings, usePutContentApprovalSettings } from "@/shared/api/generated/content/content";
import type { ContentApprovalSettingsChange, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { ChainEditor, type RoleHolders, type SavedStep } from "./ChainEditor";
import { KINDS } from "./pieces";
import { StandIn, type StandInChange } from "./StandIn";
import { SuggestedChains } from "./SuggestedChains";

/** Admins only: who approves each kind of piece by default, and whether an approval link can be made (off until you turn it on; the CRM sends nothing). */
export function ApprovalSettingsDialog({ team, onClose }: { team: TeamMember[] | undefined; onClose: () => void }) {
  const queryClient = useQueryClient();
  const settings = useGetContentApprovalSettings();
  const save = usePutContentApprovalSettings();
  const apply = async (data: { email_link_approval?: boolean; approvers?: Record<string, string | null>; chains?: Record<string, SavedStep[] | null>; role_holders?: RoleHolders; delegate?: StandInChange }) => {
    try {
      await save.mutateAsync({ data: data as ContentApprovalSettingsChange }); // the stand-in kinds are plain strings here; the server checks them
      await queryClient.invalidateQueries({ queryKey: getGetContentApprovalSettingsQueryKey() });
      toast.success("Saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Approval settings" description="Who approves each kind of piece by default, and the approval link." footer={<Button onClick={onClose}>Done</Button>}>
      {settings.isLoading || !settings.data ? (
        <Skeleton className="h-48" />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm font-medium">Approval links</p>
              <p className="text-sm text-fg-muted">Lets someone make a single-use link for an approver, who still has to sign in. Off by default. Nothing is emailed from here: you pass the link on.</p>
            </div>
            <Switch label="Approval links" checked={settings.data.email_link_approval} disabled={save.isPending} onChange={(on) => void apply({ email_link_approval: on })} />
          </div>
          <ChainEditor chains={settings.data.chains} holders={settings.data.role_holders} team={team} busy={save.isPending} onSave={(kind, steps) => apply({ chains: { [kind]: steps } })} onHolder={(role, id) => apply({ role_holders: { [role]: id } })} />
          <SuggestedChains team={team} onDone={() => void queryClient.invalidateQueries({ queryKey: getGetContentApprovalSettingsQueryKey() })} />
          <StandIn value={settings.data.delegate} team={team} busy={save.isPending} onSave={(delegate) => apply({ delegate })} />
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium">Standing approver by kind</p>
            {KINDS.map((kind) => (
              <label key={kind.value} className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)] items-center gap-2 text-sm">
                <span className="truncate">{kind.label}</span>
                <Select
                  aria-label={`Approver for ${kind.label}`}
                  value={settings.data.approvers[kind.value]?.id ?? ""}
                  disabled={save.isPending}
                  onChange={(event) => void apply({ approvers: { [kind.value]: event.target.value || null } })}
                >
                  <option value="">Nobody set</option>
                  {team?.map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.name}
                    </option>
                  ))}
                </Select>
              </label>
            ))}
          </div>
        </div>
      )}
    </Dialog>
  );
}
