import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getAgentDefaultsReadQueryKey, useAgentDefaultsRead, useAgentDefaultsReset, useAgentDefaultsSave } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { AgentRoles } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { Button, Select, Skeleton, toast } from "@/shared/ui";

const ROLES = ["research", "draft", "checker", "package"] as const;
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be saved. Try again.");

/** "Default agents" under an editable content type (admins only): for each channel of the type, which Studio slot does the research, the draft, the check and the packaging when its Agent mode is Live. The list of agents is
 *  the CRM's enabled marketing.agent.* slots; a refused save says why and changes nothing; Reset goes back to the seed. Nothing is sent, started or spent. */
export function DefaultAgentsBlock({ typeKey }: { typeKey: string }) {
  const query = useAgentDefaultsRead();
  const queryClient = useQueryClient();
  const save = useAgentDefaultsSave();
  const reset = useAgentDefaultsReset();
  const [draft, setDraft] = useState<Record<string, AgentRoles>>({});
  const [error, setError] = useState<string | null>(null);
  if (query.isPending) return <Skeleton className="h-24 w-full" />;
  if (query.isError || !query.data) return null; // not a marketing admin (403): no block
  const rows = query.data.channels.filter((c) => c.type_key === typeKey);
  if (rows.length === 0) return null;
  const agents = query.data.agents.filter((a) => a.value !== "stub (test)");
  const after = { onSuccess: () => { setError(null); setDraft({}); void queryClient.invalidateQueries({ queryKey: getAgentDefaultsReadQueryKey() }); }, onError: (e: unknown) => setError(why(e)) };
  return (
    <section aria-label="Default agents" className="flex flex-col gap-2 border-t border-line-subtle pt-3">
      <h3 className="text-xs font-semibold">Default agents</h3>
      <p className="text-xs text-fg-muted">Used when a channel's Agent mode is switched to Live. The agents are the Studio slots set up in the CRM; a slot that is off is not offered.</p>
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
      <div className="flex flex-col gap-2">
        {rows.map((row) => {
          const roles = { ...row.roles, ...(draft[row.channel] ?? {}) };
          return (
            <div key={row.channel} className="flex flex-col gap-1.5 rounded-md border border-line-subtle p-2">
              <span className="break-words text-xs font-medium">{row.channel}{row.overridden ? <span className="ml-1 font-normal text-fg-subtle">(changed)</span> : null}</span>
              <div className="flex flex-wrap items-center gap-2">
                {ROLES.map((role) => (
                  <label key={role} className="flex flex-col gap-0.5 text-2xs text-fg-subtle">{query.data.role_labels[role]}
                    <Select aria-label={`${row.channel}: ${query.data.role_labels[role]}`} className="w-60 max-w-full text-xs" value={roles[role] ?? ""} onChange={(e) => setDraft({ ...draft, [row.channel]: { ...roles, [role]: e.target.value || null } })}>
                      <option value="">None</option>
                      {agents.map((a) => <option key={a.value} value={a.value}>{a.label}{a.selectable ? "" : ` (${a.reason ?? "not ready"})`}</option>)}
                      {roles[role] && !agents.some((a) => a.value === roles[role]) ? <option value={roles[role]!}>{roles[role]} (Slot not set up)</option> : null}
                    </Select>
                  </label>
                ))}
                <Button size="sm" disabled={!draft[row.channel] || save.isPending} onClick={() => save.mutate({ channel: row.channel, data: roles }, { ...after, onSuccess: () => { after.onSuccess(); toast.success("Default agents saved. Nothing was started."); } })}>Save</Button>
              </div>
            </div>
          );
        })}
      </div>
      <div><Button size="sm" variant="secondary" disabled={reset.isPending || !rows.some((r) => r.overridden)} onClick={() => reset.mutate({}, { ...after, onSuccess: () => { after.onSuccess(); toast.success("Back to the starting agents."); } })}>Reset to the seed</Button></div>
    </section>
  );
}
