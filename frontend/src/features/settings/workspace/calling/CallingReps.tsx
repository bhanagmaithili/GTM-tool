import { Users } from "lucide-react";
import { useState } from "react";

import type { AircallCheck, CallingRep, CallingRepChange, CallingSettings } from "@/shared/api/generated/model";
import { Button, Select, Tag } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { suggestedUser, suggestions } from "./repMatch";

interface Props {
  view: CallingSettings;
  aircall: AircallCheck | null;
  onMap: (rep: CallingRep, change: CallingRepChange) => Promise<void>;
}

/**
 * Each rep's Aircall user and the number they call from (spec 54.2; Rakesh 4 Nov: a number per rep). An email match is only a
 * suggestion until an admin saves it: Aircall dials for a rep only from what's saved.
 */
export function CallingReps({ view, aircall, onMap }: Props) {
  const users = aircall?.users ?? [];
  const numbers = aircall?.numbers ?? [];
  const off = !view.can_edit || !aircall?.ok;
  const pending = off ? [] : suggestions(view.reps, users);
  const [saving, setSaving] = useState(false);
  const saveAll = async () => {
    setSaving(true);
    for (const { rep, user } of pending) await onMap(rep, { aircall_user_id: user.id, aircall_user_email: user.email ?? null });
    setSaving(false);
  };
  return (
    <SettingsCard
      title="Reps in Aircall"
      icon={<Users aria-hidden className="size-4" />}
      description={aircall?.ok ? "Pick each rep's Aircall user and number. Email matches are suggestions until you save them." : "Connect and test Aircall to pick each rep's user and number."}
      actions={pending.length ? <Button size="sm" variant="secondary" disabled={saving} onClick={() => void saveAll()}>Save all suggested matches ({pending.length})</Button> : undefined}
      tour="calling-reps"
    >
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-fg-muted">
            <tr>
              <th className="px-4 py-2 font-medium">Rep</th>
              <th className="px-4 py-2 font-medium">Aircall user</th>
              <th className="px-4 py-2 font-medium">Calls from</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle">
            {view.reps.map((rep) => {
              const suggested = off ? null : suggestedUser(rep, users);
              return (
                <tr key={rep.user.id}>
                  <td className="px-4 py-2 whitespace-nowrap">
                    <span className="font-medium text-fg">{rep.user.name}</span> {rep.set_up ? null : <Tag>Not set up</Tag>}
                    {suggested ? <Tag color="amber">Suggested, not saved</Tag> : null}
                  </td>
                  <td className="px-4 py-2">
                    <Select
                      aria-label={`Aircall user for ${rep.user.name}`}
                      className="h-8 w-auto"
                      disabled={off}
                      value={rep.aircall_user_id ?? ""}
                      onChange={(event) => {
                        const user = users.find((one) => String(one.id) === event.target.value);
                        onMap(rep, { aircall_user_id: user?.id ?? null, aircall_user_email: user?.email ?? null });
                      }}
                    >
                      <option value="">{rep.aircall_user_email ?? "Not set"}</option>
                      {users.map((user) => (
                        <option key={user.id} value={user.id}>
                          {user.name ?? user.email}
                        </option>
                      ))}
                    </Select>
                    {suggested ? (
                      <p className="mt-1 flex items-center gap-2 text-xs text-fg-muted">
                        Suggested by email: {suggested.name ?? suggested.email}
                        <Button size="xs" variant="secondary" aria-label={`Confirm ${suggested.name ?? suggested.email} for ${rep.user.name}`} onClick={() => void onMap(rep, { aircall_user_id: suggested.id, aircall_user_email: suggested.email ?? null })}>
                          Confirm
                        </Button>
                      </p>
                    ) : null}
                  </td>
                  <td className="px-4 py-2">
                    <Select
                      aria-label={`Aircall number for ${rep.user.name}`}
                      className="h-8 w-auto"
                      disabled={off}
                      value={rep.aircall_number_id ?? ""}
                      onChange={(event) => {
                        const number = numbers.find((one) => String(one.id) === event.target.value);
                        onMap(rep, { aircall_number_id: number?.id ?? null, aircall_number: number?.digits ?? null });
                      }}
                    >
                      <option value="">{rep.aircall_number ?? "Not set"}</option>
                      {numbers.map((number) => (
                        <option key={number.id} value={number.id}>
                          {number.digits}
                          {number.name ? ` · ${number.name}` : ""}
                        </option>
                      ))}
                    </Select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </SettingsCard>
  );
}
