import { Field, Textarea } from "@/shared/ui";

/** Proof points as claim text, one per line, in the owner's own words: what a v2 drafter reads as its proof points (the ticked labels above stay for the older drafter). Each line is at most 300 characters. */
export function ProofText({ lines, onChange }: { lines: string[]; onChange: (lines: string[]) => void }) {
  return (
    <Field label="Proof points as claims" hint="One claim per line, in your own words (at most 300 characters each). Only claims you know are true and approved.">
      <Textarea rows={3} value={lines.join("\n")} onChange={(e) => onChange(e.target.value.split("\n"))} />
    </Field>
  );
}
