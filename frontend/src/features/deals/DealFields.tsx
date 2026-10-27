import { Copy, X } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { PersonRef, TeamMember } from "@/shared/api/generated/model";
import { Button, Input, Person, PersonPicker, Popover, PopoverContent, PopoverTrigger, Tag, toast } from "@/shared/ui";

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="px-4 py-4 md:px-5">
      <h2 className="mb-2 text-xs font-medium text-fg-muted">{title}</h2>
      <dl className="flex flex-col gap-0.5">{children}</dl>
    </section>
  );
}

export function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7.25rem_minmax(0,1fr)] items-start gap-2">
      <dt className="truncate pt-1.5 text-sm text-fg-muted">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  );
}

interface OwnerProps {
  label: string;
  person: PersonRef | null;
  team: TeamMember[] | undefined;
  role: "ae" | "sdr";
  readOnly: boolean;
  onPick: (userId: string | null) => Promise<unknown>;
}

/** An owner slot with a teammate picker. */
export function OwnerField({ label, person, team, role, readOnly, onPick }: OwnerProps) {
  const [open, setOpen] = useState(false);
  if (readOnly) return <div className="py-1">{person ? <Person name={person.name} /> : <span className="text-sm text-fg-subtle">—</span>}</div>;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`Change ${label}`} className="-mx-1.5 flex min-h-7 w-full items-center rounded-md px-1.5 py-1 text-left hover:bg-surface-overlay">
          {person ? <Person name={person.name} /> : <span className="text-sm text-fg-subtle">Assign</span>}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-60">
        <PersonPicker
          people={team}
          preferRole={role}
          currentId={person?.id}
          onPick={(userId) => {
            setOpen(false);
            if (userId !== (person?.id ?? null)) void onPick(userId).catch(() => undefined);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

/** A date that saves when picked; blank clears it. */
export function DateField({ label, value, readOnly, onSave }: { label: string; value: string | null; readOnly: boolean; onSave: (value: string | null) => Promise<unknown> }) {
  if (readOnly) return <div className="py-1 text-sm text-fg">{value ?? <span className="text-fg-subtle">—</span>}</div>;
  return (
    <input
      type="date"
      aria-label={label}
      key={value ?? "none"}
      defaultValue={value ?? ""}
      onChange={(event) => {
        const next = event.target.value || null;
        if (next !== value) void onSave(next).catch(() => undefined);
      }}
      className="my-0.5 h-7 w-full rounded-md border border-transparent bg-transparent px-1.5 text-sm text-fg hover:border-line focus:border-accent focus:outline-none"
    />
  );
}

/** Tags: Enter adds one, × removes it. */
export function TagsField({ tags, readOnly, onSave }: { tags: string[]; readOnly: boolean; onSave: (tags: string[]) => Promise<unknown> }) {
  const [draft, setDraft] = useState("");
  return (
    <div className="flex flex-wrap items-center gap-1 py-1">
      {tags.map((tag) => (
        <Tag key={tag}>
          {tag}
          {readOnly ? null : (
            <button type="button" aria-label={`Remove ${tag}`} className="-mr-0.5 ml-0.5 rounded hover:text-fg" onClick={() => void onSave(tags.filter((t) => t !== tag)).catch(() => undefined)}>
              <X className="size-3" />
            </button>
          )}
        </Tag>
      ))}
      {readOnly ? (
        tags.length ? null : <span className="text-sm text-fg-subtle">—</span>
      ) : (
        <Input
          value={draft}
          aria-label="Add a tag"
          placeholder="Add tag"
          className="h-7 w-24 text-xs"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            const value = draft.trim();
            if (event.key === "Enter" && value) {
              event.preventDefault();
              setDraft("");
              if (!tags.includes(value)) void onSave([...tags, value]).catch(() => undefined);
            }
          }}
        />
      )}
    </div>
  );
}

/** The deal's CC address: CC it on a thread and the emails land on the deal. */
export function CcAddress({ address }: { address: string | null }) {
  if (!address) return <p className="py-1 text-sm text-fg-subtle">Shared inbox sync isn't set up here.</p>;
  return (
    <div className="flex items-center gap-1 py-0.5">
      <span className="min-w-0 truncate text-sm text-fg">{address}</span>
      <Button size="icon-sm" variant="ghost" aria-label="Copy CC address" onClick={() => void navigator.clipboard.writeText(address).then(() => toast.success("CC address copied"))}>
        <Copy />
      </Button>
    </div>
  );
}

/** A short list of choices shown as tags, edited from a checklist. */
export function ChoicesField({ label, values, choices, readOnly, onSave }: { label: string; values: string[]; choices: { value: string; label: string }[]; readOnly: boolean; onSave: (values: string[]) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const tags = (
    <span className="flex flex-wrap gap-1">
      {values.length ? values.map((value) => <Tag key={value}>{choices.find((choice) => choice.value === value)?.label ?? value}</Tag>) : <span className="text-sm text-fg-subtle">{readOnly ? "—" : `Add ${label.toLowerCase()}`}</span>}
    </span>
  );
  if (readOnly) return <div className="py-1">{tags}</div>;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`Edit ${label}`} className="-mx-1.5 flex min-h-7 w-full items-center rounded-md px-1.5 py-1 text-left hover:bg-surface-overlay">
          {tags}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-64 p-1">
        {choices.map((choice) => (
          <label key={choice.value} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm text-fg hover:bg-surface-overlay">
            <input
              type="checkbox"
              className="size-3.5 accent-accent"
              checked={values.includes(choice.value)}
              onChange={(event) => void onSave(event.target.checked ? [...values, choice.value] : values.filter((value) => value !== choice.value)).catch(() => undefined)}
            />
            {choice.label}
          </label>
        ))}
      </PopoverContent>
    </Popover>
  );
}
