import { Button, Field, Input } from "@/shared/ui";
import { Choice } from "./forms";

export interface Condition { field: string; values: string }

/** "utm_source=linkedin|reddit;utm_medium=paid" as conditions, and back. A blank rule is no conditions. */
export function parseRule(rule: string | null | undefined): Condition[] {
  return (rule ?? "").split(";").map((p) => p.trim()).filter(Boolean).map((p) => { const [field, ...rest] = p.split("="); return { field: field.trim(), values: rest.join("=").trim() }; });
}
export const formatRule = (conditions: Condition[]) => conditions.filter((c) => c.field && c.values.trim()).map((c) => `${c.field}=${c.values.split("|").map((v) => v.trim()).filter(Boolean).join("|")}`).join(";");

/** Pick the lead fields a source is counted by: a field from the real list, then its value or values. A field with a fixed list of values offers only those, so a wrong one cannot be typed. */
export function RuleBuilder({ value, onChange, fields, fixed }: { value: Condition[]; onChange: (c: Condition[]) => void; fields: string[]; fixed: Record<string, string[]> }) {
  const set = (i: number, patch: Partial<Condition>) => onChange(value.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const toggle = (i: number, v: string) => {
    const now = value[i].values.split("|").filter(Boolean);
    set(i, { values: (now.includes(v) ? now.filter((x) => x !== v) : [...now, v]).join("|") });
  };
  return (
    <div className="flex flex-col gap-2">
      {value.map((c, i) => (
        <fieldset key={i} className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
          <legend className="px-1 text-xs text-fg-muted">{i === 0 ? "Counted when" : "and"}</legend>
          <Field label="Lead field"><Choice label={`Lead field ${i + 1}`} value={c.field} none="Pick a lead field" options={fields.map((f) => ({ value: f, label: f }))} onChange={(f) => set(i, { field: f, values: "" })} /></Field>
          {fixed[c.field] ? (
            <div role="group" aria-label={`Values of ${c.field}`} className="flex flex-wrap gap-1.5">
              {fixed[c.field].map((v) => <Button key={v} type="button" size="sm" variant={c.values.split("|").includes(v) ? "primary" : "secondary"} aria-pressed={c.values.split("|").includes(v)} onClick={() => toggle(i, v)}>{v}</Button>)}
            </div>
          ) : (
            <Field label="Value (use | for any of several; a trailing * matches by start)"><Input aria-label={`Values of lead field ${i + 1}`} value={c.values} onChange={(e) => set(i, { values: e.target.value })} /></Field>
          )}
          <Button type="button" size="sm" variant="ghost" className="self-start" onClick={() => onChange(value.filter((_, j) => j !== i))}>Remove this condition</Button>
        </fieldset>
      ))}
      <Button type="button" size="sm" className="self-start" onClick={() => onChange([...value, { field: "", values: "" }])}>{value.length ? "Add a condition (and)" : "Count by a lead field"}</Button>
    </div>
  );
}
