import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { isApiError } from "@/shared/api/http";
import { chooseFolder, clearMyFolder, indexStatus, myFolder, reindex, resetIndex, workspaceFolder, type DriveFolder, type Scope } from "@/shared/api/legacyIntegrations";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { FolderPicker } from "./FolderPicker";

const FIVE_SECONDS = 5_000;
const ONE_HOUR = 60 * 60_000;

interface Props {
  scope: Scope;
  /** Gmail is connected: Drive access comes with it. */
  connected: boolean;
  canChange: boolean;
}

/** One Drive folder Zippy reads: which folder, what's indexed, and the controls to resync, rebuild or reset it. */
export function KnowledgeFolder({ scope, connected, canChange }: Props) {
  const queryClient = useQueryClient();
  const workspace = scope === "admin";
  const [picking, setPicking] = useState(false);
  const [watchSince, setWatchSince] = useState<number | null>(null);
  const [showFiles, setShowFiles] = useState(false);
  const folder = useQuery({ queryKey: ["settings-drive-folder", scope], queryFn: workspace ? workspaceFolder : myFolder, enabled: connected });
  const status = useQuery({
    queryKey: ["settings-index", scope],
    queryFn: () => indexStatus(scope),
    enabled: connected,
    // While a run is going, check every few seconds for up to an hour.
    refetchInterval: (query) => (query.state.data?.indexing && (!watchSince || Date.now() - watchSince < ONE_HOUR) ? FIVE_SECONDS : false),
  });
  const s = status.data;
  const autoStarted = useRef(false);

  const run = async (force: boolean, quiet = false) => {
    try {
      const result = await reindex(scope, force);
      setWatchSince(Date.now());
      if (!quiet)
        toast.success(result.report?.status === "already_running" ? "Already indexing this folder" : "Indexing started", { description: "Large folders take a few minutes." });
      await queryClient.invalidateQueries({ queryKey: ["settings-index", scope] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start indexing");
    }
  };

  // A folder that has never been read gets read once, without anyone asking.
  useEffect(() => {
    if (autoStarted.current || !connected || !folder.data?.folder_id || !s || s.indexing || s.total_files > 0 || s.last_report) return;
    autoStarted.current = true;
    void run(false, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected, folder.data?.folder_id, s]);

  const pick = async (picked: DriveFolder) => {
    setPicking(false);
    try {
      await chooseFolder(scope, picked);
      toast.success(workspace ? "Workspace folder saved" : "Drive folder saved");
      await queryClient.invalidateQueries({ queryKey: ["settings-drive-folder", scope] });
      await run(false, true);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that folder");
    }
  };
  const act = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
      await queryClient.invalidateQueries({ queryKey: ["settings-index", scope] });
      await queryClient.invalidateQueries({ queryKey: ["settings-drive-folder", scope] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    }
  };

  const chosen = folder.data?.folder_id ? folder.data : null;
  const lastIndexed =
    (s?.files ?? [])
      .map((file) => file.last_indexed_at ?? "")
      .sort()
      .pop() || null;
  const report = s?.last_report;
  return (
    <SettingsCard
      title={workspace ? "Workspace folder" : "Your folder"}
      icon={<FolderOpen aria-hidden className="size-4 text-fg-muted" />}
      status={s?.indexing ? <Tag color="blue">Indexing…</Tag> : chosen ? <Tag color="green">{chosen.folder_name}</Tag> : <Tag>Not chosen</Tag>}
      description={workspace ? "Shared with everyone: Zippy reads it for every user. Only admins choose it." : "Only you: Zippy reads it when you ask."}
      actions={
        canChange && connected ? (
          <>
            <Button size="sm" variant="secondary" onClick={() => setPicking(true)}>
              {chosen ? "Change folder" : "Choose folder"}
            </Button>
            {chosen && !workspace ? (
              <Button size="sm" variant="ghost" onClick={() => void act(clearMyFolder, "Folder cleared")}>
                Clear
              </Button>
            ) : null}
          </>
        ) : undefined
      }
    >
      {!connected ? (
        <p className="px-4 py-3 text-sm text-fg-muted">Connect your Gmail first: Drive access is granted with it.</p>
      ) : status.isLoading || folder.isLoading ? (
        <Skeleton className="m-4 h-20" />
      ) : chosen ? (
        <div className="flex flex-col gap-3 px-4 py-3">
          {chosen.owner_email ? <p className="text-xs text-fg-muted">{`Owned by ${chosen.owner_email}`}</p> : null}
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            <span>{`${formatNumber(s?.total_files ?? 0)} files`}</span>
            <span>{`${formatNumber(s?.total_chunks ?? 0)} passages`}</span>
            {s?.skipped ? <span className="text-fg-muted">{`${s.skipped} skipped`}</span> : null}
            {s?.failed ? <span className="text-danger">{`${s.failed} failed`}</span> : null}
            <span className="text-fg-muted">{lastIndexed ? `Synced ${formatRelative(lastIndexed)}` : "Never synced"}</span>
          </div>
          {report && !s?.indexing ? (
            <p className="text-xs text-fg-muted">{`Last run: indexed ${report.files_indexed} of ${report.files_scanned} files · ${report.chunks_written} passages · ${report.files_skipped_unchanged} unchanged · ${report.files_failed} failed`}</p>
          ) : null}
          {canChange ? (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" disabled={s?.indexing} onClick={() => void run(false)}>
                Sync changes
              </Button>
              <Button size="sm" variant="ghost" disabled={s?.indexing} onClick={() => void run(true)}>
                Rebuild everything
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={!s?.total_files || s?.indexing}
                onClick={() => {
                  if (window.confirm("Delete everything Zippy indexed from this folder? Your Drive files stay as they are.")) void act(() => resetIndex(scope), "Index cleared");
                }}
              >
                Reset index
              </Button>
              {s?.files.length ? (
                <Button size="sm" variant="ghost" onClick={() => setShowFiles(!showFiles)}>
                  {showFiles ? "Hide files" : `Show files (${s.files.length})`}
                </Button>
              ) : null}
            </div>
          ) : null}
          {showFiles ? (
            <ul className="max-h-72 divide-y divide-line-subtle overflow-y-auto rounded-md border border-line text-sm">
              {(s?.files ?? []).slice(0, 50).map((file) => (
                <li key={file.id} className="flex items-center justify-between gap-3 px-3 py-1.5">
                  <a href={file.web_view_link} target="_blank" rel="noreferrer" className="min-w-0 truncate text-fg hover:underline">
                    {file.name}
                  </a>
                  <span className={file.last_error ? "shrink-0 text-xs text-danger" : "shrink-0 text-xs text-fg-muted"}>
                    {file.last_error ?? `${file.qdrant_chunk_count} passages`}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">{canChange ? "Choose a folder for Zippy to read." : "No folder chosen yet."}</p>
      )}
      {picking ? (
        <FolderPicker
          title={workspace ? "Choose the workspace folder" : "Choose your folder"}
          description={workspace ? "Everyone's Zippy reads this folder." : "Only your Zippy reads this folder."}
          onPick={(picked) => void pick(picked)}
          onClose={() => setPicking(false)}
        />
      ) : null}
    </SettingsCard>
  );
}
