import { MERGE_FIELDS } from "./stepCopy";

/** Buttons that drop a field into the text: "First name" becomes {{first_name}}. */
export function MergeChips({ onInsert }: { onInsert: (key: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Insert a field">
      <span className="mr-1 text-xs text-fg-muted">Insert</span>
      {MERGE_FIELDS.map((field) => (
        <button
          key={field.key}
          type="button"
          // Keep the cursor where it is in the box being edited.
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => onInsert(field.key)}
          className="h-6 rounded-[5px] border border-line bg-surface px-1.5 text-xs text-fg-muted hover:border-accent hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
        >
          {field.label}
        </button>
      ))}
    </div>
  );
}
