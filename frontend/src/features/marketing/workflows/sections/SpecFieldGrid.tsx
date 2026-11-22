import type { PersonRef, WorkflowField, WorkflowOption } from "@/shared/api/generated/model";
import { Field, Input } from "@/shared/ui";
import { FieldInput, shown, visible, type Values } from "../FieldInput";

type Opt = WorkflowOption & { reason?: string | null };
/** The server's field plus what a derived, read-only field carries: the flag and where it comes from. The value to show is in the section's values (a plain string, "" when the source has nothing: shown as Not connected). */
export type SpecField = WorkflowField & { read_only?: boolean; source?: string | null };

const text = (value: unknown): string => (Array.isArray(value) ? value.join(", ") : value == null ? "" : String(value));

/** Ticks where some options are greyed with their reason (the Engines Perplexity and Gemini that BeaconTrack does not carry): a greyed option cannot be ticked and says why next to it. */
function Ticks({ field, value, onChange, readOnly }: { field: SpecField; value: unknown; onChange: (v: unknown) => void; readOnly: boolean }) {
  const chosen = Array.isArray(value) ? (value as string[]) : [];
  return (
    <span role="group" aria-label={field.label} className="flex flex-col gap-1">
      {((field.options ?? []) as Opt[]).map((o) => (
        <label key={o.value} className={"flex flex-wrap items-center gap-1.5 text-sm " + (o.disabled ? "text-fg-muted" : "")}>
          <input type="checkbox" disabled={readOnly || o.disabled} checked={chosen.includes(o.value)} onChange={(e) => onChange(e.target.checked ? [...chosen, o.value] : chosen.filter((v) => v !== o.value))} />
          {o.label}
          {o.disabled ? <span className="text-xs text-fg-subtle">{o.reason || field.note || "Not available yet"}</span> : null}
        </label>
      ))}
    </span>
  );
}

/** The fields of a setup section, two to a row: a read-only field shows what the CRM already knows (and where to change it), a field that depends on another shows only while it applies, ticks may have greyed options with a reason. Nothing is shown that does not work. */
export function SpecFieldGrid({ fields, values, onChange, people, readOnly }: { fields: SpecField[]; values: Values; onChange: (key: string, v: unknown) => void; people: PersonRef[]; readOnly: boolean }) {
  const list = fields.filter((f) => visible(f, values));
  return (
    <div className="grid min-w-0 gap-x-5 gap-y-3 md:grid-cols-2">
      {list.map((f) => {
        const ticks = f.kind === "multi" && ((f.options ?? []) as Opt[]).some((o) => o.disabled);
        return (
          <div key={f.key} className={"min-w-0 " + (ticks ? "md:col-span-2" : "")}>
            <Field label={f.label} hint={f.note || undefined} className="w-full">
              {f.read_only ? <Input aria-label={f.label} readOnly value={text(shown(f, values)) || "Not connected"} />
                : ticks ? <Ticks field={f} value={shown(f, values)} onChange={(v) => onChange(f.key, v)} readOnly={readOnly} />
                  : <FieldInput field={f} value={shown(f, values)} onChange={(v) => onChange(f.key, v)} people={people} readOnly={readOnly} siblings={values} />}
            </Field>
          </div>
        );
      })}
    </div>
  );
}
