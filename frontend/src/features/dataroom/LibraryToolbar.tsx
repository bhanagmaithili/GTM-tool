import type { LibraryStage } from "@/shared/api/generated/model";
import { Button, MultiSelect, SearchInput, Segmented, SortMenu, Toolbar } from "@/shared/ui";
import { DEFAULT_VIEW, SORTS, type Audience, type View } from "./filters";

const AUDIENCES: { value: Audience; label: string }[] = [
  { value: "all", label: "All" },
  { value: "shareable", label: "Shareable" },
  { value: "internal", label: "Internal" },
];

/** Search across the library and the playbook, then narrow by deal stage and who it can go to. */
export function LibraryToolbar({ view, update, stages, showFilters }: { view: View; update: (change: Partial<View>) => void; stages: LibraryStage[]; showFilters: boolean }) {
  const filtered = view.stages.length > 0 || view.audience !== DEFAULT_VIEW.audience;
  return (
    <Toolbar>
      <SearchInput
        value={view.q}
        onChange={(q) => update({ q })}
        placeholder={stages.length ? "Search decks, docs, videos and the playbook" : "Search decks, docs and videos"}
        aria-label="Search the Data room"
        className="w-full sm:w-80"
      />
      {showFilters ? (
        <>
          {stages.length ? (
            <MultiSelect
              label="Deal stage"
              options={stages.map((stage) => ({ value: stage.id, label: stage.label }))}
              value={view.stages}
              onChange={(next) => update({ stages: next })}
            />
          ) : null}
          <Segmented label="Who it can go to" options={AUDIENCES} value={view.audience} onChange={(audience) => update({ audience })} />
          {filtered ? (
            <Button variant="ghost" size="sm" onClick={() => update({ stages: [], audience: "all" })}>
              Clear
            </Button>
          ) : null}
          <div className="ml-auto">
            <SortMenu options={SORTS} value={view.sort} onChange={(sort) => update({ sort })} />
          </div>
        </>
      ) : null}
    </Toolbar>
  );
}
