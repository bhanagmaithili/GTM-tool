import { Field } from "@/shared/ui";

type StepLike = { agent_action?: string | null; studio_agent?: string | null; enabled?: boolean | null };

/** The Checker of a channel is not a setting: it is the agent on its Review step whose action is "checker". Shown read only, as derived; a channel with no checker step shows nothing. */
export function DerivedChecker({ steps }: { steps?: StepLike[] }) {
  const step = (steps ?? []).find((s) => s.enabled !== false && s.agent_action === "checker" && (s.studio_agent ?? "").trim() !== "" && s.studio_agent !== "none");
  if (!step) return null;
  return (
    <Field label="Checker" hint="Read from this channel's Review step (its agent). Change it under Workflow steps.">
      <span className="text-sm break-words">{step.studio_agent}</span>
    </Field>
  );
}
