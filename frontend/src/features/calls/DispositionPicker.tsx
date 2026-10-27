import type { PicklistOption } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Kbd, Tooltip, type TagColor } from "@/shared/ui";
import { groupDispositions } from "./callRules";

const SELECTED: Record<TagColor, string> = {
  green: "border-tag-green-fg bg-tag-green-bg text-tag-green-fg",
  blue: "border-tag-blue-fg bg-tag-blue-bg text-tag-blue-fg",
  amber: "border-tag-amber-fg bg-tag-amber-bg text-tag-amber-fg",
  red: "border-tag-red-fg bg-tag-red-bg text-tag-red-fg",
  purple: "border-tag-purple-fg bg-tag-purple-bg text-tag-purple-fg",
  pink: "border-tag-pink-fg bg-tag-pink-bg text-tag-pink-fg",
  teal: "border-tag-teal-fg bg-tag-teal-bg text-tag-teal-fg",
  orange: "border-tag-orange-fg bg-tag-orange-bg text-tag-orange-fg",
  gray: "border-tag-gray-fg bg-tag-gray-bg text-tag-gray-fg",
};

interface Props {
  options: PicklistOption[] | undefined;
  value: string;
  onChange: (value: string) => void;
}

/** Every disposition on screen at once, grouped, each one key away. */
export function DispositionPicker({ options, value, onChange }: Props) {
  const groups = groupDispositions(options ?? []);
  return (
    <div role="radiogroup" aria-label="Disposition" className="flex flex-col gap-2.5">
      {groups.map((group) => (
        <div key={group.group}>
          <div className="mb-1 text-xs font-medium text-fg-muted">{group.label}</div>
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {group.options.map(({ option, key }) => {
              const active = option.value === value;
              return (
                <Tooltip key={option.value} content={option.hint ?? option.label}>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={active}
                    aria-keyshortcuts={key}
                    onClick={() => onChange(option.value)}
                    className={cn(
                      "flex min-h-8 items-center gap-2 rounded-md border px-2 py-1 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      active ? SELECTED[(option.color as TagColor) ?? "gray"] : "border-line text-fg hover:border-fg-subtle hover:bg-surface-overlay",
                    )}
                  >
                    {key ? <Kbd className="shrink-0 uppercase">{key}</Kbd> : null}
                    <span className="min-w-0 flex-1 leading-snug">{option.label}</span>
                  </button>
                </Tooltip>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
