import type { PersonRef, WorkflowField } from "@/shared/api/generated/model";
import { Input, Select, Switch } from "@/shared/ui";
import { PeopleMultiSelect } from "./detail/PeopleMultiSelect";
import { SOURCE_HELP } from "./sourceHelp";
import { allowedOptions } from "./visibility";

export type Values = Record<string, unknown>;

/** Whether a field shows: a field that depends on another is shown only while that one holds one of its values. */
export function visible(field: WorkflowField, values: Values): boolean {
  if (!field.when) return true;
  const current = values[field.when];
  const as = Array.isArray(current) ? current.map(String) : [String(current ?? "")];
  return as.some((v) => (field.when_in ?? []).includes(v));
}

/** The value a field shows: what is saved, else the page's default for an untouched field. */
export const shown = (field: WorkflowField, values: Values): unknown => (field.key in values ? values[field.key] : field.default ?? (field.kind === "multi" || field.kind === "people" ? [] : ""));

/** One field of a setup section, by its kind. A greyed option cannot be picked; a person list is the CRM's users, never pre-filled. */
export function FieldInput({ field, value, onChange, people, readOnly, siblings = {} }: { field: WorkflowField; value: unknown; onChange: (v: unknown) => void; people: PersonRef[]; readOnly?: boolean; siblings?: Values }) {
  const label = field.label;
  if (field.kind === "dropdown") {
    return (
      <Select aria-label={label} value={String(value ?? "")} disabled={readOnly} onChange={(e) => onChange(e.target.value)}>
        {field.required ? null : <option value="">Not set</option>}
        {field.required && !value ? <option value="">Choose…</option> : null}
        {allowedOptions(field, siblings).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}{o.disabled && !o.label.endsWith(")") ? " (not available yet)" : ""}</option>)}
      </Select>
    );
  }
  if (field.kind === "people") {
    return <PeopleMultiSelect label={label} people={people} value={Array.isArray(value) ? (value as string[]) : []} onChange={onChange} readOnly={readOnly} />;
  }
  if (field.kind === "multi") {
    const options = (field.options ?? []).map((o) => ({ value: o.value, label: o.label }));
    const chosen = Array.isArray(value) ? (value as string[]) : [];
    const help = field.key === "sources" ? SOURCE_HELP : {};
    return (
      <span role="group" aria-label={label} className={Object.keys(help).length ? "flex flex-col gap-2" : "flex flex-wrap gap-x-4 gap-y-1"}>
        {options.map((o) => (
          <span key={o.value} className="flex flex-col">
            <label className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" disabled={readOnly} checked={chosen.includes(o.value)} aria-describedby={help[o.value] ? `help-${field.key}-${o.value}` : undefined} onChange={(e) => onChange(e.target.checked ? [...chosen, o.value] : chosen.filter((v) => v !== o.value))} />
              {o.label}
            </label>
            {help[o.value] ? <span id={`help-${field.key}-${o.value}`} className="ml-6 text-xs text-fg-muted">{help[o.value]}</span> : null}
          </span>
        ))}
      </span>
    );
  }
  if (field.kind === "onoff") return <Switch label={label} checked={value === true} disabled={readOnly} onChange={onChange} />;
  if (field.kind === "person") {
    return (
      <Select aria-label={label} value={String(value ?? "")} disabled={readOnly} onChange={(e) => onChange(e.target.value)}>
        <option value="">Not chosen</option>
        {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </Select>
    );
  }
  return <Input aria-label={label} type={field.kind === "number" ? "number" : field.kind === "date" ? "date" : "text"} min={field.kind === "number" ? 1 : undefined} value={String(value ?? "")} disabled={readOnly} onChange={(e) => onChange(e.target.value)} />;
}
