import { AlertTriangle, ArrowDown, ArrowUp, Copy, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tag, Tooltip } from "@/shared/ui";
import { KIND_ICON, KIND_TINT, type DraftStep } from "./stepCopy";

interface Props {
  step: DraftStep;
  number: number;
  total: number;
  day: number;
  timing: string;
  type: string;
  detail: string | null;
  chips: string[];
  problems: string[];
  selected: boolean;
  editable: boolean;
  /** The "+" above this card (or the line, when the steps can't change). */
  before: ReactNode;
  onSelect: () => void;
  onMove: (by: -1 | 1) => void;
  onDuplicate: () => void;
  onRemove: () => void;
}

/** One step as a card: when it happens, what it is in words, and anything that isn't the default. */
export function FlowStep({ step, number, total, day, timing, type, detail, chips, problems, selected, editable, before, onSelect, onMove, onDuplicate, onRemove }: Props) {
  const Icon = KIND_ICON[step.kind];
  return (
    <li className="flex flex-col items-center">
      {before}
      <div
        className={cn(
          "w-full rounded-lg border bg-surface shadow-card transition-colors",
          selected ? "border-accent ring-2 ring-ring" : "border-line hover:border-fg-subtle/50",
        )}
      >
        <div className="flex items-start gap-3 py-3 pr-2 pl-3.5">
          <span aria-hidden className={cn("mt-0.5 grid size-8 shrink-0 place-items-center rounded-md [&_svg]:size-4", KIND_TINT[step.kind])}>
            <Icon />
          </span>
          <button
            type="button"
            onClick={onSelect}
            aria-pressed={selected}
            aria-label={`Step ${number}, Day ${day}: ${type}, ${timing.toLowerCase()}${problems.length ? `, ${problems.length} to fix` : ""}`}
            className="min-w-0 flex-1 rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="flex items-center gap-1.5 text-xs text-fg-muted">
              {timing}
              <span aria-hidden>·</span>
              <Tooltip content="Assumes each step before it is done the day it's due">
                <span>Day {day}</span>
              </Tooltip>
            </span>
            <span className="mt-0.5 flex items-baseline gap-1.5 text-sm font-medium text-fg">
              <span className="text-fg-subtle tabular-nums">{number}</span>
              {type}
            </span>
            {detail ? <span className="mt-0.5 block truncate text-sm text-fg-muted">{detail}</span> : null}
            {chips.length ? (
              <span className="mt-2 flex flex-wrap gap-1">
                {chips.map((chip) => (
                  <Tag key={chip}>{chip}</Tag>
                ))}
              </span>
            ) : null}
            {problems.length ? (
              <span className="mt-2 flex flex-col gap-1">
                {problems.map((problem) => (
                  <span key={problem} className="flex items-start gap-1.5 text-xs text-warning">
                    <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
                    {problem}
                  </span>
                ))}
              </span>
            ) : null}
          </button>
          {editable ? (
            <Menu>
              <MenuTrigger asChild>
                <Button size="icon-sm" variant="ghost" aria-label={`More actions for step ${number}`}>
                  <MoreHorizontal />
                </Button>
              </MenuTrigger>
              <MenuContent>
                <MenuItem onSelect={onSelect}>
                  <Pencil /> Edit
                </MenuItem>
                <MenuItem onSelect={onDuplicate}>
                  <Copy /> Duplicate
                </MenuItem>
                <MenuItem disabled={number === 1} onSelect={() => onMove(-1)}>
                  <ArrowUp /> Move up
                </MenuItem>
                <MenuItem disabled={number === total} onSelect={() => onMove(1)}>
                  <ArrowDown /> Move down
                </MenuItem>
                <MenuSeparator />
                <MenuItem className="text-danger" onSelect={onRemove}>
                  <Trash2 /> Delete
                </MenuItem>
              </MenuContent>
            </Menu>
          ) : null}
        </div>
      </div>
    </li>
  );
}

/** The line between two steps, with the "+" when steps can be added. */
export function Connector({ children }: { children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center">
      <span aria-hidden className="h-2 w-px bg-line" />
      {children ?? <span aria-hidden className="h-5 w-px bg-line" />}
      <span aria-hidden className="h-2 w-px bg-line" />
    </div>
  );
}
