import { useQueryClient } from "@tanstack/react-query";
import { EyeOff, X } from "lucide-react";
import { useState } from "react";

import { addNeverLogEntry, getGetNeverLogQueryKey, removeNeverLogEntry, useGetNeverLog } from "@/shared/api/generated/mailboxes/mailboxes";
import type { NeverLogEntry } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Skeleton, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const COPY = {
  everyone: {
    title: "Never log, for everyone",
    description: "Email with these addresses or domains isn't logged from anyone's mailbox: investors, lawyers, recruiters. A domain covers its subdomains.",
    empty: "Nothing yet: every email with a prospect is logged.",
    readOnly: "Admins and whoever manages the team change this list.",
  },
  mine: {
    title: "Never log from my mailbox",
    description: "Keep personal correspondents out of the CRM. Only your mailbox skips these; teammates' mailboxes don't.",
    empty: "Nothing yet: email with anyone at a prospect's company is logged.",
    readOnly: "",
  },
};

/** The never-log list: the one for everyone's mailbox, or the viewer's own. */
export function NeverLogCard({ everyone, canEdit }: { everyone: boolean; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const list = useGetNeverLog();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const copy = everyone ? COPY.everyone : COPY.mine;
  if (list.isLoading) return <Skeleton className="h-40" />;
  const entries: NeverLogEntry[] = (everyone ? list.data?.everyone : list.data?.mine) ?? [];
  const editable = canEdit && (!everyone || Boolean(list.data?.can_edit_everyone));
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetNeverLogQueryKey() });

  /** Runs a change; ``work`` resolves to what to tell the person once it's saved. */
  const run = async (work: () => Promise<string>) => {
    setBusy(true);
    try {
      toast.success(await work());
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
    } finally {
      setBusy(false);
    }
  };
  const add = () =>
    run(async () => {
      const entry = await addNeverLogEntry({ value, everyone });
      setValue("");
      return `${entry.value} won't be logged from now on`;
    });

  return (
    <SettingsCard title={copy.title} icon={<EyeOff aria-hidden className="size-4 text-fg-muted" />} description={copy.description} readOnlyNote={editable ? undefined : copy.readOnly || undefined}>
      {editable ? (
        <form
          className="flex flex-wrap items-center gap-2 px-4 py-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (value.trim()) void add();
          }}
        >
          <Input aria-label="Address or domain to never log" value={value} onChange={(event) => setValue(event.target.value)} placeholder="someone@firm.com or firm.com" className="h-8 w-72 max-w-full" />
          <Button size="sm" type="submit" variant="secondary" disabled={busy || !value.trim()}>
            Add
          </Button>
        </form>
      ) : null}
      {entries.length ? (
        entries.map((entry) => (
          <SettingRow key={entry.id} label={entry.value} description={[entry.kind === "domain" ? "Domain" : "Address", entry.added_by ? `added by ${entry.added_by}` : null].filter(Boolean).join(", ")}>
            {editable ? (
              <Button size="icon-sm" variant="ghost" aria-label={`Log ${entry.value} again`} disabled={busy} onClick={() =>
                  void run(async () => {
                    await removeNeverLogEntry(entry.id);
                    return `${entry.value} is logged again from now on`;
                  })
                }
              >
                <X />
              </Button>
            ) : null}
          </SettingRow>
        ))
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">{copy.empty}</p>
      )}
    </SettingsCard>
  );
}
