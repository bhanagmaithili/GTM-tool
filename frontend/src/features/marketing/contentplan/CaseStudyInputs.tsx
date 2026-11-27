import { Field, Textarea } from "@/shared/ui";
import type { CaseStudyBrief } from "./planApi";

/** For a case study slot: what the team that ran the implementation (PCS) knows, in separate boxes. The writer reads it with the brief as the team's own words; numbers still come from approved facts. */
export function CaseStudyInputs({ value, onChange }: { value: CaseStudyBrief | null | undefined; onChange: (next: CaseStudyBrief) => void }) {
  const now: CaseStudyBrief = { customer_context: null, implementation_notes: null, verified_metrics: [], ...value };
  return (
    <section aria-label="Case study inputs" className="flex flex-col gap-3 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <h3 className="text-sm font-semibold">Case study inputs from the PCS team</h3>
      <Field label="Customer context" hint="Who the customer is and what they needed.">
        <Textarea rows={3} value={now.customer_context ?? ""} onChange={(e) => onChange({ ...now, customer_context: e.target.value })} />
      </Field>
      <Field label="Implementation notes" hint="What was implemented, how, and what happened on the way.">
        <Textarea rows={4} value={now.implementation_notes ?? ""} onChange={(e) => onChange({ ...now, implementation_notes: e.target.value })} />
      </Field>
      <Field label="Results the team has checked" hint="One per line (at most 300 characters each). The writer gets these as the team's numbers; they are not approved facts, so approve the facts for the customer too.">
        <Textarea rows={3} value={now.verified_metrics.join("\n")} onChange={(e) => onChange({ ...now, verified_metrics: e.target.value.split("\n") })} />
      </Field>
    </section>
  );
}
