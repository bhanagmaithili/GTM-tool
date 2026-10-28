import { X } from "lucide-react";

import type { FlagGroupRead, PicklistOption } from "@/shared/api/generated/model";
import { Button, Input, Textarea, Tooltip } from "@/shared/ui";
import { ColorPicker } from "../ui/ColorPicker";
import { FlagGroups } from "../ui/FlagGroups";
import type { Renamed } from "./itemEdits";
import { OptionItems } from "./OptionItems";

interface Props {
  option: PicklistOption;
  groups: FlagGroupRead[];
  /** What the hint holds when it's long text, e.g. "Email". */
  template?: string | null;
  isNew: boolean;
  canRemove: boolean;
  disabled: boolean;
  onChange: (option: PicklistOption) => void;
  onRemove: () => void;
  /** A flag only one option may carry was switched on here. */
  onExclusive: (flag: string) => void;
  /** What the field calls an option's own choices (its second dropdown), when it has them. */
  itemsTitle?: string | null;
  savedItems?: string[];
  renamed?: Renamed;
  onItems?: (items: string[], renamed: Renamed) => void;
}

/** One option: its colour, name and description, the behaviour it carries, and its stored value. */
export function OptionEditor({ option, groups, template, isNew, canRemove, disabled, onChange, onRemove, onExclusive, itemsTitle, savedItems = [], renamed = {}, onItems }: Props) {
  const flags = option.flags ?? {};
  const hint = option.hint ?? "";
  return (
    <div className="flex flex-col gap-2 border-b border-line-subtle py-2.5">
      <div className="flex items-start gap-2">
        <ColorPicker value={option.color ?? "gray"} onChange={(color) => onChange({ ...option, color })} disabled={disabled} />
        <Input aria-label="Name" value={option.label} disabled={disabled} onChange={(event) => onChange({ ...option, label: event.target.value })} className="h-8 min-w-0 flex-1" />
        <Tooltip content={isNew ? "Made from the name when you save" : "What records store. It never changes, so renaming is safe."}>
          <span className="mt-2 hidden max-w-36 truncate text-xs text-fg-subtle sm:inline">{isNew ? "new" : option.value}</span>
        </Tooltip>
        {canRemove ? (
          <Tooltip content="Remove: records that already use it keep it; it's just not offered any more">
            <Button size="icon" variant="ghost" aria-label={`Remove ${option.label || "option"}`} onClick={onRemove} disabled={disabled}>
              <X />
            </Button>
          </Tooltip>
        ) : null}
      </div>
      {template ? (
        <Textarea
          aria-label={template}
          placeholder={template}
          value={hint}
          disabled={disabled}
          rows={Math.min(8, Math.max(3, hint.split("\n").length))}
          onChange={(event) => onChange({ ...option, hint: event.target.value })}
          className="ml-9 text-sm"
        />
      ) : (
        <Input
          aria-label="Description"
          placeholder="Description (optional): shown as a tip where it's picked"
          value={hint}
          disabled={disabled}
          onChange={(event) => onChange({ ...option, hint: event.target.value })}
          className="ml-9 h-8 w-auto text-xs"
        />
      )}
      {itemsTitle && option.items && onItems ? (
        <OptionItems label={option.label || "this option"} title={itemsTitle} items={option.items} saved={savedItems} renamed={renamed} disabled={disabled} onChange={onItems} />
      ) : null}
      {groups.length ? (
        <FlagGroups groups={groups} flags={flags} disabled={disabled} onChange={(next) => onChange({ ...option, flags: next })} onExclusive={onExclusive} className="ml-9" />
      ) : null}
    </div>
  );
}
