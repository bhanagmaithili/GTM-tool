import { useMemo, useState } from "react";

import { SavedViewsMenu, toast } from "@/shared/ui";
import type { SavedView } from "@/shared/session/savedViews";
import type { ProspectFilters } from "./useProspectListState";
import { useViewCounts } from "./useViewCounts";

interface Props {
  views: SavedView<ProspectFilters>[];
  activeId: string | undefined;
  onOpen: (id: string) => void;
  onSave: (name: string) => void;
  onDelete: (id: string) => void;
  /** Filters have been changed and aren't saved yet. */
  offerSave: boolean;
  readOnly: boolean;
}

/** Someone's own Prospects views. Counts are worked out when the menu opens, as each one is a call. */
export function ProspectSavedViews({ views, activeId, onOpen, onSave, onDelete, offerSave, readOnly }: Props) {
  const [open, setOpen] = useState(false);
  const countable = useMemo(() => views.map((view) => ({ id: view.id, patch: view.filters })), [views]);
  const counts = useViewCounts(countable, open);
  return (
    <SavedViewsMenu
      views={views}
      activeId={activeId}
      counts={counts}
      onApply={onOpen}
      onDelete={onDelete}
      onSave={(name) => {
        onSave(name);
        toast.success(`Saved "${name}"`);
      }}
      offerSave={offerSave}
      readOnly={readOnly}
      onOpenChange={setOpen}
      description="Keeps the filters, Mine or All, and the sort. Only you see your views."
    />
  );
}
