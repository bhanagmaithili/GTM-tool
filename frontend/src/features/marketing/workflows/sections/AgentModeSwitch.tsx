import { useState } from "react";

import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Segmented, Tag, toast } from "@/shared/ui";
import { useChannelTemplate } from "./useChannelTemplate";

/** The admin's ONE switch per channel: Test (every agent step uses the stub inside the CRM) or Live agents (the agents for this kind of channel). Live is refused with its plain reason, and nothing changes, unless every
 *  agent has a ready Studio slot and the daily spend cap is above 0. It never switches by itself, and a change re-opens approval. Not shown to anyone but marketing admins, nor for a channel with no agent steps. */
export function AgentModeSwitch({ data }: { data: WorkflowChannelDetail }) {
  const { data: me } = useMe();
  const { view, setAgentMode, switching } = useChannelTemplate(data.channel.id);
  const [refused, setRefused] = useState<string | null>(null);
  if (!view || !meCan(me, "marketing_admin") || !view.editable || view.allow_agent === false) return null;
  const mode = view.template.agent_mode ?? "test";
  const ceo = me?.role === "ceo"; // plugging in live agents is the CEO's own act (like switching a channel on); a marketing admin can still put a live channel back on test
  const change = (next: "test" | "live") => {
    if (next === mode) return;
    setRefused(null);
    setAgentMode(next, { onSuccess: () => toast.success(next === "live" ? "Live agents switched on for this channel. It needs approving again." : "Back on the test agent. It needs approving again."), onError: setRefused });
  };
  return (
    <section className="flex flex-col gap-1.5 rounded-md border border-line-subtle bg-surface-overlay p-3" aria-label="Agent mode">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-sm font-semibold">Agent mode</h3>
        <Segmented label="Agent mode" value={mode} onChange={change} disabled={!ceo && mode === "test"} options={[{ value: "test", label: "Test (stub)" }, { value: "live", label: "Live agents" }]} />
        {switching ? <span className="text-xs text-fg-muted">Switching…</span> : null}
      </div>
      <p className="text-xs text-fg-muted">{mode === "live" ? "Live: the agent steps use the agents for this kind of channel. Real agents can run and cost money, within the daily spend cap." : "Test: every agent step uses the stub inside the CRM. Nothing real runs and nothing costs money."} {!view.saved ? "Save the steps first: the mode applies to the saved steps." : ""}</p>
      {(view.agent_preflight ?? []).length ? (
        <ul className="flex flex-col gap-0.5 text-xs" aria-label={mode === "live" ? "Agents running each stage" : "Agents Live would run"} data-testid="agent-preflight">
          <li className="text-fg-muted">{mode === "live" ? "Running now, stage by stage:" : "What Live would run, stage by stage (nothing runs until you press Live):"}</li>
          {(view.agent_preflight ?? []).map((r) => (
            <li key={r.stage} className="flex items-center gap-2"><span className="w-16 text-fg-muted">{r.label}</span><span className="font-medium">{r.agent ?? (r.kind === "by_hand" ? "Done by hand" : "No agent named: refused")}</span><Tag color={r.kind === "real" ? "green" : r.kind === "none" ? "amber" : "gray"}>{r.kind === "real" ? "Real" : r.kind === "stub" ? "Stub" : r.kind === "by_hand" ? "By hand" : "None"}</Tag></li>
          ))}
        </ul>
      ) : null}
      {!ceo ? <p className="text-xs text-fg-muted" data-testid="agent-mode-ceo">Only the CEO plugs in live agents.</p> : null}
      {refused ? <p role="alert" className="text-xs text-danger" data-testid="agent-mode-refused">{refused}</p> : null}
    </section>
  );
}
