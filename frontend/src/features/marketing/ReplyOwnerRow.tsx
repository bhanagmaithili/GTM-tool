import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetIntentSettingsQueryKey, saveIntentSettings, useGetIntentSettings } from "@/shared/api/generated/intent/intent";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";

// The shared PersonPicker lists only people who can own a record, and that leaves out the marketing role, who are exactly who this picks. The server checks the choice.
const ROW = "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none";

/** Admin only (the Intent settings answer 403 to anyone else, and then the row is not shown): who gets a reply task when neither the account nor the newsletter channel has a Marketing owner. */
export function ReplyOwnerRow() {
  const queryClient = useQueryClient();
  const settings = useGetIntentSettings({ query: { retry: false } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000 } });
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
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
              <div className="flex flex-col gap-1">
                <input
                  autoFocus
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Search teammates…"
                  aria-label="Search teammates"
                  className="h-8 rounded-md border border-line bg-surface px-2 text-base outline-none focus:border-accent sm:text-sm"
                />
                <div className="max-h-64 overflow-y-auto">
                  {query.trim() ? null : (
                    <button type="button" className={ROW} onClick={() => void save(null)}>
                      <span className="flex-1 text-fg-muted">Nobody</span>
                    </button>
                  )}
                  {(team ?? []).filter((person) => person.name.toLowerCase().includes(query.trim().toLowerCase())).map((person) => (
                    <button key={person.id} type="button" className={ROW} onClick={() => void save(person.id)}>
                      <span className="min-w-0 flex-1 truncate">{person.name}</span>
                      {person.role ? <span className="text-2xs text-fg-subtle uppercase">{person.role}</span> : null}
                    </button>
                  ))}
                </div>
              </div>
            </PopoverContent>
          </Popover>
        </div>
      </CardBody>
    </Card>
  );
}
