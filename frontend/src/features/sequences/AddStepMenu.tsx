import { Plus } from "lucide-react";
import { Fragment } from "react";

import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/shared/ui";
import { CHOICES, REVIEWED_CHOICES, type ChoiceId } from "./stepCopy";

const GROUPS = ["Emails", "Tasks for you", "Hand-off"] as const;

/** The "+" between steps: seven kinds of step in three groups, each with a line saying what it does. */
export function AddStepMenu({ label, reviewed, onPick }: { label: string; reviewed?: boolean; onPick: (choice: ChoiceId) => void }) {
  const choices = reviewed ? REVIEWED_CHOICES : CHOICES;
  return (
    <Menu>
      <MenuTrigger asChild>
        {/* A 44px target around a small circle, so it's easy to hit on a phone. */}
        <button type="button" aria-label={label} className="group grid size-11 place-items-center rounded-full focus-visible:outline-none">
          <span className="grid size-7 place-items-center rounded-full border border-line bg-surface text-fg-muted shadow-card transition-colors group-hover:border-accent group-hover:text-accent group-focus-visible:ring-2 group-focus-visible:ring-ring">
            <Plus aria-hidden className="size-4" />
          </span>
        </button>
      </MenuTrigger>
      <MenuContent align="center" className="w-80">
        {GROUPS.filter((group) => choices.some((choice) => choice.group === group)).map((group, index) => (
          <Fragment key={group}>
            {index ? <MenuSeparator /> : null}
            <MenuLabel>{group}</MenuLabel>
            {choices.filter((choice) => choice.group === group).map((choice) => (
              <MenuItem key={choice.id} onSelect={() => onPick(choice.id)} className="h-auto items-start py-1.5">
                <choice.icon aria-hidden className="mt-0.5" />
                <span className="flex min-w-0 flex-col">
                  <span className="font-medium">{choice.label}</span>
                  <span className="text-xs text-fg-muted">{choice.hint}</span>
                </span>
              </MenuItem>
            ))}
          </Fragment>
        ))}
      </MenuContent>
    </Menu>
  );
}

/** A blank sequence: one card offering every kind of step, so nobody starts from an empty page. */
export function FirstStepCard({ reviewed, onPick }: { reviewed?: boolean; onPick: (choice: ChoiceId) => void }) {
  const choices = reviewed ? REVIEWED_CHOICES : CHOICES;
  return (
    <div className="rounded-lg border border-dashed border-line px-4 py-4">
      <p className="text-sm font-medium text-fg">Add your first step</p>
      <p className="mt-0.5 text-sm text-fg-muted">It starts right away when someone is added, in their next sending hours.</p>
      <div className="mt-3 flex flex-col gap-3">
        {GROUPS.filter((group) => choices.some((choice) => choice.group === group)).map((group) => (
          <div key={group}>
            <p className="mb-1.5 text-2xs font-medium text-fg-subtle">{group}</p>
            <div className="flex flex-wrap gap-1.5">
              {choices.filter((choice) => choice.group === group).map((choice) => (
                <button
                  key={choice.id}
                  type="button"
                  title={choice.hint}
                  onClick={() => onPick(choice.id)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 text-sm text-fg shadow-card hover:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <choice.icon aria-hidden className="size-3.5 text-fg-muted" /> {choice.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
