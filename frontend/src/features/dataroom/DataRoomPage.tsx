import { BookOpen, Database, Plus } from "lucide-react";
import { useState } from "react";

import type { LibraryItem } from "@/shared/api/generated/model";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { usePageWorkspace } from "@/shared/session/workspace";
import { Button, Dialog, EmptyState, ErrorState, IconMark, Page, PageHeader, Tabs, TabsList, TabsTrigger } from "@/shared/ui";
import { ALL, counts, inTab, PLAYBOOK, refine, sortItems } from "./filters";
import type { ItemHandlers } from "./ItemActions";
import { ItemForm } from "./ItemForm";
import { GridSkeleton, ItemGrid } from "./ItemGrid";
import { ItemPreview } from "./ItemPreview";
import { LibraryToolbar } from "./LibraryToolbar";
import { ZippyReads } from "./ZippyReads";
import { Playbook } from "./Playbook";
import { playbookMatches, usePlaybook } from "./playbookLinks";
import { PlaybookMatches } from "./PlaybookMatches";
import { useDataRoomView } from "./useDataRoomView";
import { useLibrary, useLibraryActions } from "./useLibrary";

const Count = ({ n }: { n: number | undefined }) => <span className="text-fg-subtle tabular-nums">{n ?? 0}</span>;

/** The Data room: the team's decks, docs, videos and call recordings, with the sales playbook beside them. */
export default function DataRoomPage() {
  const now = useNow();
  const { query, items, categories, stages, labels } = useLibrary();
  const actions = useLibraryActions();
  const playbook = usePlaybook();
  const partner = usePageWorkspace() === "partner";
  const { data: me } = useMe();
  const { view: remembered, update, previewId, setPreviewId, anchor, showPlaybook } = useDataRoomView(categories);
  // The sales playbook, Zippy's reading and the sales pipeline's stages are Sales'; Partnerships opens on the items.
  const view = partner && remembered.tab === PLAYBOOK ? { ...remembered, tab: ALL } : remembered;
  const canShare = Boolean(me?.workspaces?.includes("partner"));
  // Rakesh, 15 Nov: in Partnerships the Data room is edited only by admins. Sales is open to the team, as before.
  const canEdit = !partner || Boolean(me?.is_admin);
  const [editing, setEditing] = useState<LibraryItem | "new" | null>(null);
  const [removing, setRemoving] = useState<LibraryItem | null>(null);

  const refined = refine(items, view, labels);
  const perTab = counts(refined);
  const shown = sortItems(inTab(refined, view.tab), view.sort);
  const matches = !partner && playbook.status === "ok" ? playbookMatches(playbook.links, view.q) : [];
  const preview = previewId ? (items.find((item) => item.id === previewId) ?? null) : null;
  const category = categories.find((option) => option.value === view.tab);
  const filtering = Boolean(view.q || view.stages.length || view.audience !== "all");

  const on: ItemHandlers = {
    preview: (item) => {
      setPreviewId(item.id);
      actions.previewed(item);
    },
    ...(canEdit
      ? {
          edit: (item: LibraryItem) => {
            setPreviewId(null);
            setEditing(item);
          },
          remove: (item: LibraryItem) => setRemoving(item),
          pin: (item: LibraryItem) => void actions.pin(item),
        }
      : {}),
    copy: (item) => void actions.copy(item),
    open: (item) => actions.open(item),
  };

  const empty = filtering
    ? {
        title: "Nothing here matches",
        description: matches.length ? "The playbook has matches below." : "Try other words, or clear the filters.",
        action: <Button onClick={() => update({ q: "", stages: [], audience: "all" })}>Clear</Button>,
      }
    : category
      ? { title: `No ${category.label.toLowerCase()} yet`, description: canEdit ? "Add one from Google Drive: paste its link and it shows up here for the whole team." : "An admin adds items here.", action: null }
      : { title: "Nothing in the Data room yet", description: canEdit ? "Add the decks, docs and videos the team sends most, and file them by deal stage." : "An admin adds items here.", action: null };

  return (
    <Page data-tour="data-room-page">
      <PageHeader
        icon={
          <IconMark>
            <Database />
          </IconMark>
        }
        title="Data room"
        description={partner ? "Collateral for partners, and what Sales shares with you." : "Decks, docs, videos and recordings for every stage, with the sales playbook beside them."}
        actions={
          canEdit ? (
            <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
              <Plus /> Add
            </Button>
          ) : undefined
        }
      />
      <Tabs value={view.tab} onValueChange={(tab) => update({ tab })}>
        <TabsList className="overflow-x-auto px-4 whitespace-nowrap md:px-6 [&>*]:shrink-0">
          <TabsTrigger value={ALL}>
            All <Count n={perTab[ALL]} />
          </TabsTrigger>
          {categories.map((option) => (
            <TabsTrigger key={option.value} value={option.value}>
              {option.label} <Count n={perTab[option.value]} />
            </TabsTrigger>
          ))}
          {partner ? null : (
            <TabsTrigger value={PLAYBOOK}>
              <BookOpen className="size-3.5" /> Sales playbook
            </TabsTrigger>
          )}
        </TabsList>
      </Tabs>
      <LibraryToolbar view={view} update={update} stages={partner ? [] : stages} showFilters={view.tab !== PLAYBOOK || Boolean(view.q)} />
      {view.tab === PLAYBOOK && !view.q ? (
        <Playbook playbook={playbook} anchor={anchor} />
      ) : (
        <div className="flex flex-col gap-5 px-4 py-4 md:px-6">
          {view.tab === ALL && !view.q && !partner ? <ZippyReads /> : null}
          {category?.hint && !view.q ? <p className="-mb-1 text-sm text-fg-muted">{category.hint}</p> : null}
          {query.isLoading ? (
            <GridSkeleton />
          ) : query.error ? (
            <ErrorState title="The Data room didn't load" description="Check the connection and try again." action={<Button onClick={() => void query.refetch()}>Retry</Button>} />
          ) : shown.length ? (
            <ItemGrid items={shown} labels={labels} now={now} on={on} />
          ) : (
            <EmptyState title={empty.title} description={empty.description} action={empty.action ?? (canEdit ? <Button onClick={() => setEditing("new")}>Add an item</Button> : undefined)} />
          )}
          {view.q ? <PlaybookMatches links={matches} onShow={showPlaybook} /> : null}
        </div>
      )}
      {preview ? <ItemPreview item={preview} labels={labels} now={now} on={on} onClose={() => setPreviewId(null)} /> : null}
      {editing ? (
        <ItemForm
          item={editing === "new" ? null : editing}
          categories={categories}
          stages={partner ? [] : stages}
          canShare={canShare}
          workspace={partner ? "partner" : "sales"}
          fallback={{ category: category?.value ?? null, stages: view.stages }}
          save={actions.save}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            if (view.tab !== ALL && view.tab !== saved.category) update({ tab: saved.category });
          }}
        />
      ) : null}
      {removing ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setRemoving(null)}
          title={`Remove “${removing.title}”?`}
          description="It's removed for everyone, and it can't be undone."
          footer={
            <>
              <Button onClick={() => setRemoving(null)}>Cancel</Button>
              <Button
                variant="danger"
                onClick={async () => {
                  if (!(await actions.remove(removing))) return;
                  if (previewId === removing.id) setPreviewId(null);
                  setRemoving(null);
                }}
              >
                Remove
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">The file itself stays where it is in Drive; only its place in the Data room goes.</p>
        </Dialog>
      ) : null}
    </Page>
  );
}
