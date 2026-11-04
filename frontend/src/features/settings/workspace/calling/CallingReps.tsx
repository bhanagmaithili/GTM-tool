import { Users } from "lucide-react";

import type { AircallCheck, CallingRep, CallingRepChange, CallingSettings } from "@/shared/api/generated/model";
import { Select, Tag } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

interface Props {
  view: CallingSettings;
  aircall: AircallCheck | null;
  onMap: (rep: CallingRep, change: CallingRepChange) => void;
}

/** Each rep's Aircall user, matched by email, and the number they call from (spec 54.2; Rakesh 4 Nov: a number per rep). */
export function CallingReps({ view, aircall, onMap }: Props) {
  const users = aircall?.users ?? [];
  const numbers = aircall?.numbers ?? [];
  const off = !view.can_edit || !aircall?.ok;
  return (
    <SettingsCard title="Reps in Aircall" icon={<Users aria-hidden className="size-4" />} description={aircall?.ok ? "Matched by email; change any that are wrong." : "Connect and test Aircall to pick each rep's user and number."} tour="calling-reps">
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
              const suggested = rep.aircall_user_id ?? users.find((user) => user.email?.toLowerCase() === rep.email?.toLowerCase())?.id ?? null;
              return (
                <tr key={rep.user.id}>
                  <td className="px-4 py-2 whitespace-nowrap">
                    <span className="font-medium text-fg">{rep.user.name}</span> {rep.set_up ? null : <Tag>Not set up</Tag>}
                  </td>
                  <td className="px-4 py-2">
                    <Select
                      aria-label={`Aircall user for ${rep.user.name}`}
                      className="h-8 w-auto"
                      disabled={off}
                      value={suggested ?? ""}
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
