import { useState } from "react";

import { Button, Input, Popover, PopoverContent, PopoverTrigger, Tag } from "@/shared/ui";
import { CRM_TAGS, MAX_TAG, tagFromText } from "./dealTags";

interface Props {
  tags: string[];
  /** Every tag any deal has, from the deal options. */
  known: string[];
  readOnly: boolean;
  onSave: (tags: string[]) => Promise<unknown>;
}

/** The deal's tags: pick from the tags other deals have, or type a new one. Tags the CRM sets stay as they are. */
export function DealTagsField({ tags, known, readOnly, onSave }: Props) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const crm = tags.filter((tag) => CRM_TAGS.has(tag));
  const mine = tags.filter((tag) => !CRM_TAGS.has(tag));
  const choices = [...new Set([...known, ...mine])].filter((tag) => !CRM_TAGS.has(tag)).sort((a, b) => a.localeCompare(b));
  const save = (next: string[]) => void onSave([...crm, ...next]).catch(() => undefined);
  const add = () => {
    const tag = tagFromText(draft, choices);
    setDraft("");
    if (tag && !mine.includes(tag)) save([...mine, tag]);
  };
  const chips = (
    <span className="flex flex-wrap gap-1">
      {tags.length ? tags.map((tag) => <Tag key={tag}>{tag}</Tag>) : <span className="text-sm text-fg-subtle">{readOnly ? "—" : "Add tags"}</span>}
    </span>
  );
  if (readOnly) return <div className="py-1">{chips}</div>;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" aria-label="Edit tags" className="-mx-1.5 flex min-h-7 w-full items-center rounded-md px-1.5 py-1 text-left hover:bg-surface-overlay">
          {chips}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-1">
        <form
          className="flex gap-1 p-1"
          onSubmit={(event) => {
            event.preventDefault();
            add();
          }}
        >
          <Input aria-label="New tag" value={draft} maxLength={MAX_TAG} placeholder="Add a new tag" onChange={(event) => setDraft(event.target.value)} />
          <Button type="submit" disabled={!tagFromText(draft, choices)}>
            Add
          </Button>
        </form>
        <div className="max-h-60 overflow-y-auto">
          {choices.map((tag) => (
            <label key={tag} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm text-fg hover:bg-surface-overlay">
              <input type="checkbox" className="size-3.5 accent-accent" checked={mine.includes(tag)} onChange={(event) => save(event.target.checked ? [...mine, tag] : mine.filter((value) => value !== tag))} />
              {tag}
            </label>
          ))}
          {choices.length === 0 ? <p className="px-2 py-1.5 text-xs text-fg-muted">No tags yet. Type one above.</p> : null}
        </div>
      </PopoverContent>
    </Popover>
  );
}
