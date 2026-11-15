import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Library, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

import { changePartnerFolder, changeSalesLibrary, getGetSalesLibraryQueryKey, syncPartnerFolder, syncSalesLibrary, useGetSalesLibrary } from "@/shared/api/generated/sales-library/sales-library";
import type { LibraryPage, LibraryRow, ProofRow } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, ErrorState, Field, Input, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { MyTemplates } from "./MyTemplates";

function Items({ rows }: { rows: LibraryRow[] }) {
  return (
    <ul className="divide-y divide-line-subtle text-sm">
      {rows.map((row) => (
        <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
          <span className="min-w-0 flex-1 basis-56">
            {row.link ? (
              <a href={row.link} target="_blank" rel="noreferrer" className="break-words text-fg hover:underline">
                {row.name}
              </a>
            ) : (
              <span className="break-words text-fg">{row.name}</span>
            )}
            <span className="block break-words text-xs text-fg-muted">{[row.motion, row.package, row.status, row.audience].filter(Boolean).join(" · ")}</span>
          </span>
          {row.link_ok === false ? <Badge tone="danger">Link broken</Badge> : row.usable ? <Badge tone="success">In use</Badge> : <Badge tone="neutral">Not sent</Badge>}
        </li>
      ))}
    </ul>
  );
}

function Proof({ rows }: { rows: ProofRow[] }) {
  return (
    <ul className="divide-y divide-line-subtle text-sm">
      {rows.map((row) => (
        <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
          <span className="min-w-0 flex-1 basis-56">
            <span className="block break-words text-fg">
              {row.client}, {row.use_case ?? row.industry}
            </span>
            <span className="block break-words text-xs text-fg-muted">
              {row.industry}
              {row.metric ? ` · ${row.metric}` : ""}
              {row.impact ? ` · ${row.impact}` : ""}
            </span>
          </span>
          {row.video_link ? (
            <a href={row.video_link} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
              {row.video_name ?? "Video"}
            </a>
          ) : null}
          {row.link_ok === false ? <Badge tone="danger">Link broken</Badge> : null}
        </li>
      ))}
    </ul>
  );
}

const names = (values: unknown) => (Array.isArray(values) ? values.map(String) : []);

function Summary({ view }: { view: LibraryPage }) {
  const summary = view.last_summary ?? {};
  const added = names(summary.added);
  const changed = names(summary.changed);
  const removed = names(summary.removed);
  return (
    <div className="flex flex-col gap-1 text-sm" data-tour="library-summary">
      <p className="text-fg">
        {view.last_sync_at ? `Last synced ${formatDateTime(view.last_sync_at)}${view.last_sync_by ? ` by ${view.last_sync_by.name}` : ""}.` : "Not synced yet."} {view.roi_inputs ? `${view.roi_inputs} ROI inputs mapped.` : ""}
      </p>
      {view.last_sync_at ? (
        <p className="break-words text-xs text-fg-muted">
          {added.length} added{added.length ? ` (${added.slice(0, 8).join(", ")})` : ""}, {changed.length} changed{changed.length ? ` (${changed.slice(0, 8).join(", ")})` : ""}, {removed.length} removed{removed.length ? ` (${removed.slice(0, 8).join(", ")})` : ""}.
        </p>
      ) : null}
      {view.last_error ? <p className="break-words rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg">{view.last_error}</p> : null}
    </div>
  );
}

/** The Partnerships Data room folder: blank until an admin pastes one, and then its files are the Partnerships items in the Data room. */
function PartnerFolderCard({ view, editable, busy, act }: { view: LibraryPage; editable: boolean; busy: boolean; act: (work: () => Promise<LibraryPage>, done: string) => Promise<void> }) {
  const folder = view.partner_folder;
  const [link, setLink] = useState(folder.link ?? "");
  useEffect(() => setLink(folder.link ?? ""), [folder.link]);
  const added = names(folder.summary?.added).length;
  const changed = names(folder.summary?.changed).length;
  const removed = names(folder.summary?.removed).length;
  return (
    <SettingsCard
      tour="library-partner-folder"
      title="Partnerships Data room folder"
      icon={<Library aria-hidden className="size-4 text-fg-muted" />}
      description="A Google Drive folder for partner collateral. Its files show in the Data room for the Partnerships team, filed by subfolder (Decks, Videos…), and nothing is read until you paste one."
      actions={
        editable && folder.link ? (
          <Button size="sm" disabled={busy || folder.sync_pending} onClick={() => void act(() => syncPartnerFolder(), "It'll sync within a minute")}>
            <RefreshCw aria-hidden className="size-3.5" /> {folder.sync_pending ? "Syncing…" : "Sync now"}
          </Button>
        ) : null
      }
    >
      <div className="flex flex-col gap-3 px-4 py-3">
        <Field label="Folder" hint="The folder's Google Drive link or ID. Leave it empty to keep this off. Name a folder or file with M3 or M5 to give it that motion.">
          <Input data-tour="library-partner-link" value={link} disabled={!editable} placeholder="https://drive.google.com/drive/folders/…" onChange={(event) => setLink(event.target.value)} />
        </Field>
        {editable && link.trim() !== (folder.link ?? "") ? (
          <span className="flex justify-end">
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => changePartnerFolder({ link: link.trim() || null }), link.trim() ? "Saved. It'll sync within a minute" : "Turned off")}>
              Save
            </Button>
          </span>
        ) : null}
        <div className="flex flex-col gap-1 text-sm">
          <p className="text-fg">
            {folder.link ? (folder.synced_at ? `Last synced ${formatDateTime(folder.synced_at)}. ${folder.items} items in the Data room.` : "Not synced yet.") : "Off: no folder set."}
          </p>
          {folder.synced_at ? <p className="text-xs text-fg-muted">{added} added, {changed} changed, {removed} removed.</p> : null}
          {folder.error ? <p className="break-words rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg">{folder.error}</p> : null}
        </div>
      </div>
    </SettingsCard>
  );
}

/** The master link, the cached copy agents read, and what's broken (spec 33.15, 33.16). */
export function SalesLibrarySection({ canEdit, me }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetSalesLibrary({ query: { refetchInterval: (state) => (state.state.data?.sync_pending ? 5_000 : false) } });
  const [link, setLink] = useState("");
  const [templates, setTemplates] = useState("");
  const [busy, setBusy] = useState(false);
  const view = query.data;
  useEffect(() => {
    if (view) {
      setLink(view.master_link);
      setTemplates(view.templates_doc ?? "");
    }
  }, [view?.master_link, view?.templates_doc]); // eslint-disable-line react-hooks/exhaustive-deps
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !view) return <ErrorState title="The Sales Library didn't load" />;
  const editable = canEdit && view.can_edit;
  const act = async (work: () => Promise<LibraryPage>, done: string) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetSalesLibraryQueryKey(), await work());
      toast.success(done);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  const dirty = link.trim() !== view.master_link || templates.trim() !== (view.templates_doc ?? "");
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        tour="library-master"
        title="Master Sales Library"
        icon={<Library aria-hidden className="size-4 text-fg-muted" />}
        description="Deal-cycle runs read the copy kept here, never the sheet. It's checked every hour, and re-read only if the sheet changed."
        actions={
          editable ? (
            <Button size="sm" disabled={busy || view.sync_pending} data-tour="library-sync" onClick={() => void act(() => syncSalesLibrary(), "It'll sync within a minute")}>
              <RefreshCw aria-hidden className="size-3.5" /> {view.sync_pending ? "Syncing…" : "Sync now"}
            </Button>
          ) : null
        }
      >
        <div className="flex flex-col gap-3 px-4 py-3">
          <Field label="Master Sales Library" hint="The Google Sheet's link or ID. Changing it is how you move to a new library, and it's logged.">
            <Input data-tour="library-link" value={link} disabled={!editable} onChange={(event) => setLink(event.target.value)} />
          </Field>
          <Field label="Templates doc" hint="Keeps a read-only copy of the active prompts, updated whenever one changes.">
            <Input value={templates} disabled={!editable} onChange={(event) => setTemplates(event.target.value)} />
          </Field>
          {editable && dirty ? (
            <span className="flex justify-end">
              <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => changeSalesLibrary({ master_link: link.trim(), templates_doc: templates.trim() || null }), "Saved")}>
                Save
              </Button>
            </span>
          ) : null}
          <Summary view={view} />
        </div>
      </SettingsCard>
      <PartnerFolderCard view={view} editable={editable && Boolean(me.is_admin)} busy={busy} act={act} />
      {view.broken.length || view.broken_proof.length ? (
        <SettingsCard tour="library-broken" title="Links to fix" icon={<AlertTriangle aria-hidden className="size-4 text-fg-muted" />} description="These don't open for beacon.li, so they aren't sent. They're in Annie's morning email too.">
          <Items rows={view.broken} />
          <Proof rows={view.broken_proof} />
        </SettingsCard>
      ) : null}
      <SettingsCard title="What's in it">
        <Tabs defaultValue="items">
          <div className="px-4 pt-2">
            <TabsList className="shadow-none">
              <TabsTrigger value="items">Library ({view.items.length})</TabsTrigger>
              <TabsTrigger value="proof" data-tour="library-proof-tab">
                Proof points ({view.proof_points.length})
              </TabsTrigger>
              <TabsTrigger value="log">Change log</TabsTrigger>
              <TabsTrigger value="mine" data-tour="my-templates-tab">
                My templates
              </TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="items">
            <Items rows={view.items} />
          </TabsContent>
          <TabsContent value="proof">
            <Proof rows={view.proof_points} />
          </TabsContent>
          <TabsContent value="log">
            <ul className="divide-y divide-line-subtle text-sm">
              {view.log.map((row) => (
                <li key={row.id} className="break-words px-4 py-2 text-fg">
                  {formatDateTime(row.at)}
                  {row.by ? `, ${row.by.name}` : ""}: {row.kind === "link" ? `moved from ${row.old_link} to ${row.new_link}` : row.kind === "folder" ? `Partnerships folder ${row.old_link ? `moved from ${row.old_link} to ${row.new_link ?? "off"}` : `set to ${row.new_link}`}` : `synced: ${names(row.summary.added).length} added, ${names(row.summary.changed).length} changed, ${names(row.summary.removed).length} removed`}
                </li>
              ))}
            </ul>
          </TabsContent>
          <TabsContent value="mine">
            <MyTemplates readOnly={Boolean(me.impersonated_by)} />
          </TabsContent>
        </Tabs>
      </SettingsCard>
    </div>
  );
}
