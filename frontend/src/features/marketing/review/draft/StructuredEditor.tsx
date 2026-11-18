import { Field, Input, Textarea } from "@/shared/ui";
import { type Obj, humanise, isObj, orderedKeys, setIn } from "./structured";

const LONG = 80;

/** One value as a plain field. Words and numbers are text boxes, a yes/no is a tick, a list of words is one per line, an object is its own group of fields.
 * Anything more tangled (a list of objects) is kept exactly as it was: the stored text is not touched by what this editor does not show. */
function FieldFor({ doc, path, onChange, depth }: { doc: Obj; path: string[]; onChange: (next: Obj) => void; depth: number }) {
  const key = path[path.length - 1];
  const value = path.reduce<unknown>((at, part) => (isObj(at) ? at[part] : undefined), doc);
  const label = humanise(key);
  const set = (next: unknown) => onChange(setIn(doc, path, next));
  if (typeof value === "string") {
    return (
      <Field label={label}>
        {value.length > LONG || value.includes("\n") ? <Textarea rows={Math.min(10, Math.max(3, Math.ceil(value.length / 90)))} value={value} onChange={(event) => set(event.target.value)} /> : <Input value={value} onChange={(event) => set(event.target.value)} />}
      </Field>
    );
  }
  if (typeof value === "number") return <Field label={label}><Input value={String(value)} onChange={(event) => set(event.target.value.trim() !== "" && Number.isFinite(Number(event.target.value)) ? Number(event.target.value) : event.target.value)} /></Field>;
  if (typeof value === "boolean") {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={value} onChange={(event) => set(event.target.checked)} />
        {label}
      </label>
    );
  }
  if (Array.isArray(value) && value.every((item) => typeof item === "string")) {
    return (
      <Field label={`${label} (one per line)`}>
        <Textarea rows={Math.min(8, Math.max(3, value.length + 1))} value={(value as string[]).join("\n")} onChange={(event) => set(event.target.value.split("\n").filter((line) => line.trim()))} />
      </Field>
    );
  }
  if (isObj(value) && depth < 2) {
    return (
      <fieldset className="flex flex-col gap-2 rounded-md border border-border-subtle p-3">
        <legend className="px-1 text-xs text-fg-muted">{label}</legend>
        {Object.keys(value).map((child) => (
          <FieldFor key={child} doc={doc} path={[...path, child]} onChange={onChange} depth={depth + 1} />
        ))}
      </fieldset>
    );
  }
  return value === null || value === undefined ? null : <p className="text-sm text-fg-muted">{label}: kept as it is (this part cannot be edited here).</p>;
}

/** Plain fields for a structured draft of any kind: change a field and the JSON underneath changes with it, every other key kept. */
export function StructuredEditor({ doc, onChange }: { doc: Obj; onChange: (next: Obj) => void }) {
  return (
    <div className="flex flex-col gap-3">
      {orderedKeys(doc).map((key) => (
        <FieldFor key={key} doc={doc} path={[key]} onChange={onChange} depth={0} />
      ))}
    </div>
  );
}
