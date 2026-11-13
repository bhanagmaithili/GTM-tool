import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

/** Above a sequence's name: the way back to the list (Rakesh, 13 Nov: "there is no back button"). The list keeps its filter and search (useListFilters). */
export function BackToSequences() {
  return (
    <Link to="/sequences" aria-label="Back to sequences" data-tour="sequence-back" className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 text-sm font-medium text-fg-muted hover:bg-surface-overlay hover:text-fg">
      <ArrowLeft aria-hidden className="size-4" /> Back to sequences
    </Link>
  );
}
