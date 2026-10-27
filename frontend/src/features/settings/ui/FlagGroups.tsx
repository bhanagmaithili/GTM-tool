import type { FlagGroupRead } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Select, Tooltip } from "@/shared/ui";

/** One flag of a single-choice group switched on (or none), the others off. */
function choose(flags: Record<string, boolean>, group: FlagGroupRead, picked: string): Record<string, boolean> {
  const next = { ...flags };
  for (const flag of Object.keys(group.flags)) next[flag] = flag === picked;
  return next;
}

interface Props {
  groups: FlagGroupRead[];
  flags: Record<string, boolean>;
  disabled: boolean;
  /** Only the flags that are on. */
  onChange: (flags: Record<string, boolean>) => void;
  /** A flag only one item in the list may carry was switched on here. */
  onExclusive: (flag: string) => void;
  className?: string;
}

/** The behaviour an option or stage carries, as its groups describe it: a choice where only one applies, toggles otherwise. */
export function FlagGroups({ groups, flags, disabled, onChange, onExclusive, className }: Props) {
  const set = (next: Record<string, boolean>) => onChange(Object.fromEntries(Object.entries(next).filter(([, on]) => on)));
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2", className)}>
      {groups.map((group) =>
        group.single ? (
          <label key={group.title} className="flex max-w-full min-w-0 items-center gap-1.5 text-xs text-fg-muted">
            {group.help ? (
              <Tooltip content={group.help}>
                <span className="cursor-help underline decoration-dotted underline-offset-2">{group.title}</span>
              </Tooltip>
            ) : (
              group.title
            )}
            <Select
              value={Object.keys(group.flags).find((flag) => flags[flag]) ?? ""}
              disabled={disabled}
              className="h-7 w-auto min-w-0 text-xs"
              onChange={(event) => set(choose(flags, group, event.target.value))}
            >
              <option value="">{group.none}</option>
              {Object.entries(group.flags).map(([flag, label]) => (
                <option key={flag} value={flag}>
                  {label}
                </option>
              ))}
            </Select>
          </label>
        ) : (
          <span key={group.title} className="flex flex-wrap items-center gap-1 text-xs text-fg-muted">
            {group.title}
            {Object.entries(group.flags).map(([flag, label]) => (
              <Tooltip key={flag} content={group.help || label}>
                <button
                  type="button"
                  aria-pressed={Boolean(flags[flag])}
                  disabled={disabled}
                  onClick={() => {
                    const on = !flags[flag];
                    set({ ...flags, [flag]: on });
                    if (on && group.one_option) onExclusive(flag);
                  }}
                  className={cn(
                    "rounded-md border px-1.5 py-0.5 transition-colors disabled:cursor-default",
                    flags[flag] ? "border-accent bg-accent/10 text-fg" : "border-line text-fg-muted hover:text-fg",
                  )}
                >
                  {label}
                </button>
              </Tooltip>
            ))}
          </span>
        ),
      )}
    </div>
  );
}
