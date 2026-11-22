import type { ChannelTemplateView, TemplateStep } from "@/shared/api/generated/model";
import { useMe } from "@/shared/session/me";
import { Tag } from "@/shared/ui";

const named = (steps: TemplateStep[], pick: (s: TemplateStep) => boolean) => steps.find((s) => s.enabled !== false && pick(s) && s.studio_agent)?.studio_agent ?? null;

/** What the Summary says about the channel's agent mode, read only: Test (stub) or a clear Live tag with the agents the steps name (draft, check, package). Shown to marketing admins, for the types that have agent steps. */
export function AgentModeRow({ view }: { view: ChannelTemplateView | undefined }) {
  const { data: me } = useMe();
  if (!view || !(me?.role === "ceo" || (me?.capabilities ?? []).includes("marketing_admin")) || !view.editable || view.allow_agent === false) return null;
  const live = view.template.agent_mode === "live";
  const steps = view.template.steps ?? [];
  const parts = [["draft", named(steps, (s) => s.kind === "agent" && s.agent_action !== "research" && !/^(research|find threads)/i.test(s.label ?? ""))], ["check", named(steps, (s) => s.kind === "review")], ["package", named(steps, (s) => s.kind === "publish")]]
    .filter(([, name]) => name).map(([role, name]) => `${role}=${name}`);
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
      <dt className="w-40 shrink-0 text-fg-muted">Agent mode</dt>
      <dd className="flex min-w-0 flex-wrap items-center gap-2">
        {live ? <Tag color="green">Live</Tag> : <Tag color="gray">Test (stub)</Tag>}
        <span className="min-w-0 break-words text-fg-muted" data-testid="agent-mode-agents">{live ? (parts.length ? parts.join(", ") : "No agents named yet") : "Every agent step uses the test agent"}</span>
      </dd>
    </div>
  );
}
