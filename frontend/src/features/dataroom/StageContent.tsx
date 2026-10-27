import { ExternalLink, Link2 } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge, Button, Card, CardHeader } from "@/shared/ui";
import { forStage } from "./filters";
import { KINDS } from "./kinds";
import { Thumbnail } from "./Thumbnail";
import { useLibrary, useLibraryActions } from "./useLibrary";

/** On a deal: what the Data room has for the deal's stage, to send or use without leaving the deal. */
export function StageContent({ stage }: { stage: string }) {
  const { items, labels, query } = useLibrary();
  const actions = useLibraryActions();
  if (query.isLoading || query.error) return null;
  const picks = forStage(items, stage);
  const browse = `/data-room?stage=${encodeURIComponent(stage)}`;
  return (
    <Card className="mb-4">
      <CardHeader
        title={`From the Data room · for ${labels.stage(stage)}`}
        actions={
          <Link to={browse} className="text-xs text-fg-muted underline-offset-2 hover:text-fg hover:underline">
            {picks.length ? "See all" : "Open the Data room"}
          </Link>
        }
      />
      {picks.length ? (
        <ul className="divide-y divide-line-subtle">
          {picks.map((item) => (
            <li key={item.id} className="flex items-center gap-3 px-4 py-2">
              <Thumbnail kind={item.kind} src={item.thumbnail_url} className="h-9 w-14 rounded" iconClassName="size-4" />
              <div className="min-w-0 flex-1">
                <button type="button" onClick={() => actions.open(item)} className="block max-w-full truncate text-left text-sm font-medium text-fg hover:underline">
                  {item.title}
                </button>
                <p className="truncate text-xs text-fg-muted">
                  {KINDS[item.kind].label} · {labels.category(item.category)}
                  {item.description ? ` · ${item.description}` : ""}
                </p>
              </div>
              {item.internal ? <Badge tone="warning">Internal</Badge> : null}
              <Button variant="ghost" size="icon" aria-label={`Copy the link to ${item.title}`} title="Copy link" onClick={() => void actions.copy(item)}>
                <Link2 />
              </Button>
              <Button variant="ghost" size="icon" aria-label={`Open ${item.title}`} title="Open in a new tab" onClick={() => actions.open(item)}>
                <ExternalLink />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">
          Nothing is filed for this stage yet.{" "}
          <Link to={browse} className="text-fg underline underline-offset-2">
            Add the deck or doc deals here need
          </Link>{" "}
          and every deal at this stage gets it.
        </p>
      )}
    </Card>
  );
}
