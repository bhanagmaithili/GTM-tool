import { UserRound } from "lucide-react";
import { useState } from "react";

import { savePartnerDefaultSdr } from "@/shared/api/generated/sourcing/sourcing";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

/** The SDR a partner account gets when it has none, applied when its AE is picked. Empty means nobody. */
export function PartnerSdrCard({ view, onSaved }: { view: SourcingSettingsView; onSaved: (view: SourcingSettingsView) => void }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000 } });
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const save = async (sdrId: string | null) => {
    setOpen(false);
    setSaving(true);
    try {
      onSaved(await savePartnerDefaultSdr({ sdr_id: sdrId }));
      toast.success(sdrId ? "Default SDR saved" : "Default SDR cleared");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the default SDR");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      title="Default SDR for partner accounts"
      icon={<UserRound aria-hidden className="size-4 text-fg-muted" />}
      description="A partner account with no SDR gets this person when its AE is picked. Accounts that already have an SDR, and ones assigned before this is set, keep what they have. Empty means nobody."
    >
      <SettingRow label="Default SDR">
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="secondary" disabled={!view.can_edit || saving}>
              {view.partner_default_sdr?.name ?? "None"}
            </Button>
          </PopoverTrigger>
          <PopoverContent side="bottom" className="w-60">
            <PersonPicker people={team} preferRole="sdr" partnerFirst currentId={view.partner_default_sdr?.id ?? null} onPick={(sdrId) => void save(sdrId)} />
          </PopoverContent>
        </Popover>
      </SettingRow>
    </SettingsCard>
  );
}
