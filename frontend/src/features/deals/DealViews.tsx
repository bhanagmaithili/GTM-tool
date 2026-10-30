import { Bookmark, Check, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { useGetPlan } from "@/shared/api/generated/plan/plan";
import { usePreference } from "@/shared/session/preferences";
import { Button, Dialog, Field, Input, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, toast } from "@/shared/ui";
import { filtersOf, noFilters, type DealFilters, type DealListState } from "./useDealListState";

interface SavedView {
  id: string;
  name: string;
  filters: Partial<DealFilters>;
}

const QUALIFIED = "__qualified__";
const same = (a: string[] = [], b: string[] = []) => a.length === b.length && a.every((value) => b.includes(value));

interface Props {
  state: DealListState;
  update: (patch: Partial<DealListState>) => void;
}

/**
 * Views: a set of filters one click away. "Qualified pipeline" is everyone's, its stages set in Settings → Sales plan,
 * and keeps the AE you've picked, so switching reps is one click. Anyone can save the filters they're on as their own.
 */
export function DealViews({ state, update }: Props) {
  const [views, setViews] = usePreference<SavedView[]>("deals.views", []);
  const plan = useGetPlan({ query: { staleTime: 10 * 60_000 } });
  const qualified = plan.data?.settings.qualified_stages ?? [];
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");

  const onQualified = qualified.length > 0 && same(state.stage, qualified) && !state.mine;
  const active = views.find((view) => JSON.stringify(view.filters) === JSON.stringify(filtersOf(state)));
  const label = onQualified ? "Qualified pipeline" : (active?.name ?? "Views");

  const save = () => {
    const trimmed = name.trim();
    if (!trimmed) return;
    const next = [...views.filter((view) => view.name.toLowerCase() !== trimmed.toLowerCase()), { id: crypto.randomUUID(), name: trimmed, filters: filtersOf(state) }];
    setViews(next.slice(-20));
    setNaming(false);
    setName("");
    toast.success(`Saved "${trimmed}"`);
  };

  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" variant={onQualified || active ? "secondary" : "ghost"} aria-label="Pipeline views">
            <Bookmark /> {label}
          </Button>
        </MenuTrigger>
        <MenuContent align="start" className="w-64">
          <MenuLabel>Views</MenuLabel>
          <MenuItem key={QUALIFIED} disabled={!qualified.length} onSelect={() => update({ ...noFilters(), stage: qualified, owner: state.owner, mine: false })}>
            {onQualified ? <Check /> : <span className="size-4" />} Qualified pipeline
          </MenuItem>
          {views.map((view) => (
            <MenuItem key={view.id} onSelect={() => update({ ...noFilters(), ...view.filters })} className="group">
              {view === active ? <Check /> : <span className="size-4" />}
              <span className="min-w-0 flex-1 truncate">{view.name}</span>
              <button
                type="button"
                aria-label={`Delete the view ${view.name}`}
                className="rounded p-0.5 text-fg-subtle opacity-0 group-hover:opacity-100 group-data-[highlighted]:opacity-100 hover:text-danger"
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  setViews(views.filter((other) => other.id !== view.id));
                }}
              >
                <Trash2 className="size-3.5" />
              </button>
            </MenuItem>
          ))}
          <MenuSeparator />
          <MenuItem onSelect={() => setNaming(true)}>
            <Plus /> Save these filters as a view…
          </MenuItem>
        </MenuContent>
      </Menu>
      <Dialog
        open={naming}
        onOpenChange={setNaming}
        title="Save as a view"
        description="Keeps the filters, My or All deals and the sort. Only you see your views."
        footer={
          <>
            <Button onClick={() => setNaming(false)}>Cancel</Button>
            <Button variant="primary" disabled={!name.trim()} onClick={save}>
              Save view
            </Button>
          </>
        }
      >
        <Field label="Name">
          <Input autoFocus value={name} placeholder="e.g. Bhavya's qualified deals" onChange={(event) => setName(event.target.value)} onKeyDown={(event) => event.key === "Enter" && save()} />
        </Field>
      </Dialog>
    </>
  );
}
