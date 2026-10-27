import { ExternalLink, FileWarning } from "lucide-react";

import { Button, EmptyState, Skeleton } from "@/shared/ui";
import { PLAYBOOK_PATH, type Playbook as PlaybookState } from "./playbookLinks";

/** The Sales Lifecycle SOP, full height, opened at a stage when a search result points into it. */
export function Playbook({ playbook, anchor }: { playbook: PlaybookState; anchor: string | null }) {
  if (playbook.status === "checking") return <Skeleton className="m-4 h-[60vh] md:m-6" />;
  if (playbook.status === "missing") {
    return (
      <EmptyState
        icon={FileWarning}
        title="The sales playbook isn't deployed here"
        description="It's a document that ships with the app, from frontend/public/data-room/index.html. Once it's committed and deployed, it shows here."
      />
    );
  }
  const src = anchor ? `${PLAYBOOK_PATH}#${anchor}` : PLAYBOOK_PATH;
  return (
    <div className="flex flex-col gap-2 px-4 py-3 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-muted">
          How a deal moves from sourcing to close: 13 stages, the decisions at each, and {playbook.links.length} templates and guides they use.
        </p>
        <Button size="sm" onClick={() => window.open(src, "_blank", "noopener,noreferrer")}>
          <ExternalLink /> Open in a new tab
        </Button>
      </div>
      <iframe key={src} src={src} title="Sales Lifecycle SOP" className="h-[calc(100dvh-13rem)] min-h-[32rem] w-full rounded-lg border border-line bg-surface" />
    </div>
  );
}
