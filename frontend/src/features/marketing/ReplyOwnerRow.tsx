import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetIntentSettingsQueryKey, saveIntentSettings, useGetIntentSettings } from "@/shared/api/generated/intent/intent";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";

/** Admin only (the Intent settings answer 403 to anyone else, and then the row is not shown): who gets a reply task when neither the account nor the newsletter channel has a Marketing owner. */
export function ReplyOwnerRow() {
  const queryClient = useQueryClient();
  const settings = useGetIntentSettings({ query: { retry: false } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000 } });
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  if (!settings.data?.can_edit) return null;
  const currentId = settings.data.settings.content_reply_owner_id ?? null;
  const current = team?.find((person) => person.id === currentId);
  const save = async (userId: string | null) => {
    setOpen(false);
    setSaving(true);
    try {
      await saveIntentSettings({ content_reply_owner_id: userId ?? "" });
      await queryClient.invalidateQueries({ queryKey: getGetIntentSettingsQueryKey() });
      toast.success(userId ? "Saved" : "Cleared");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save it. Try again.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Card>
      <CardHeader title="Who gets reply tasks" />
      <CardBody className="flex flex-col gap-2">
        <p className="text-sm text-fg-muted">A reply task goes to the account's owner when they work in Marketing, then to the owner of the Newsletter channel, then to this person, then to whoever uploaded the file. Empty means nobody.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
              <Button size="sm" variant="secondary" disabled={saving} aria-label="Content reply owner">
                {current?.name ?? (currentId ? "A user who has since left" : "Nobody")}
              </Button>
            </PopoverTrigger>
            <PopoverContent side="bottom" className="w-60">
              <PersonPicker people={team} currentId={currentId} onPick={(userId) => void save(userId)} />
            </PopoverContent>
          </Popover>
        </div>
      </CardBody>
    </Card>
  );
}
