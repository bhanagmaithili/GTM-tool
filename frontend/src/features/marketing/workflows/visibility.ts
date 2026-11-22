import type { WorkflowField, WorkflowSection } from "@/shared/api/generated/model";

type Values = Record<string, unknown>;
type Conditional = { options_by?: string | null; options_map?: Record<string, string[]> };

/** The options a person may pick now. A field whose choices depend on another field of its section (the publish modes a destination supports) lists only those, plus any greyed option, which always stays with its reason. Nothing here changes what is saved. */
export function allowedOptions(field: WorkflowField, values: Values) {
  const { options_by: by, options_map: map } = field as WorkflowField & Conditional;
  const options = field.options ?? [];
  if (!by || !map) return options;
  const allowed = map[String(values[by] ?? "")];
  return allowed ? options.filter((o) => o.disabled || allowed.includes(o.value)) : options;
}

/** Whether a whole section applies: Research inputs only while the channel has a Research step. A section with no condition always shows; what a hidden section saved stays. */
export function sectionApplies(section: WorkflowSection, agentActions: string[]): boolean {
  const needs = (section as WorkflowSection & { needs_step?: string | null }).needs_step;
  return !needs || agentActions.includes(needs);
}

type StepLike = { kind?: string | null; agent_action?: string | null; enabled?: boolean | null };

/** What each enabled step's agent does, the way the server reads a template (agent_binding.actions_of): a step's own action wins; agent steps with none are research, except the last, which drafts when no step says so. */
export function agentActions(steps: StepLike[] | undefined): string[] {
  const list = (steps ?? []).filter((s) => s.enabled !== false);
  const own = (s: StepLike) => (s.agent_action && s.agent_action !== "none" ? s.agent_action : "");
  const plain = list.filter((s) => s.kind === "agent" && !own(s));
  const drafted = list.some((s) => s.kind === "agent" && own(s) === "draft");
  return list.map((s) => own(s) || (s.kind === "agent" ? (s === plain[plain.length - 1] && !drafted ? "draft" : "research") : "")).filter(Boolean);
}
