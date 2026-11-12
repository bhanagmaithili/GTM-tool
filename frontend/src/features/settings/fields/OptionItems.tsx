import { Plus, X } from "lucide-react";
import { slug } from "../anchors";
import { useState } from "react";

import { Button, Input, Tooltip } from "@/shared/ui";
import { removeItem, renameItem, type Renamed } from "./itemEdits";

interface Props {
  /** The option's name, e.g. "LinkedIn Ads". */
  label: string;
  /** What the field calls these choices, e.g. "Options". */
  title: string;
  items: string[];
  /** The option's choices as saved, to tell a rename from a new one. */
  saved: string[];
  renamed: Renamed;
  disabled: boolean;
  onChange: (items: string[], renamed: Renamed) => void;
}

/**
 * An option's own choices, picked in a second dropdown once it's chosen: rename in place, remove, or add one.
 * Renaming one renames it on the records that use it; removing one only stops offering it.
 */
export function OptionItems({ label, title, items, saved, renamed, disabled, onChange }: Props) {
  const [adding, setAdding] = useState("");
  const edit = { items, renamed };
  const add = () => {
    const name = adding.trim();
    if (!name) return;
    onChange([...items, name], renamed);
    setAdding("");
  };

  return (
    <ul className="ml-9 flex flex-wrap items-center gap-1.5" aria-label={`${label}: ${title.toLowerCase()}`}>
      <li className="text-xs text-fg-muted">
        <Tooltip content={`The second dropdown after picking ${label}. Once it has some, picking one is required.`}>
          <span>{title}</span>
        </Tooltip>
      </li>
      {!items.length && disabled ? <li className="text-xs text-fg-subtle">None</li> : null}
      {items.map((item, index) => (
        <li key={index} data-setting={item ? slug(item) : undefined} className="flex items-center rounded-md border border-line-subtle bg-surface-raised">
          <Input
            aria-label={`${label} option ${index + 1}`}
            value={item}
            disabled={disabled}
            onChange={(event) => {
              const next = renameItem(edit, index, event.target.value, saved);
              onChange(next.items, next.renamed);
            }}
            className="h-7 w-40 border-0 bg-transparent text-xs shadow-none"
          />
          {disabled ? null : (
            <Tooltip content="Remove: records that use it keep it; it's just not offered any more">
              <Button
                size="icon"
                variant="ghost"
                className="size-7"
                aria-label={`Remove ${item || "this option"}`}
                onClick={() => {
                  const next = removeItem(edit, index, saved);
                  onChange(next.items, next.renamed);
                }}
              >
                <X />
              </Button>
            </Tooltip>
          )}
        </li>
      ))}
      {disabled ? null : (
        <li className="flex items-center gap-1">
          <Input
            aria-label={`Add an option to ${label}`}
            placeholder={items.length ? "Add an option" : "None yet: add an option"}
            value={adding}
            onChange={(event) => setAdding(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                add();
              }
            }}
            className="h-7 w-44 text-xs"
          />
          {adding.trim() ? (
            <Button size="sm" variant="ghost" onClick={add}>
              <Plus /> Add
            </Button>
          ) : null}
        </li>
      )}
    </ul>
  );
}
