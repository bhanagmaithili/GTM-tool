import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Folder } from "lucide-react";
import { useState } from "react";

import { browseFolders, searchFolders, type DriveFolder } from "@/shared/api/legacyIntegrations";
import { Button, Dialog, EmptyState, ErrorState, SearchInput, Skeleton } from "@/shared/ui";

interface Props {
  title: string;
  description: string;
  onPick: (folder: DriveFolder) => void;
  onClose: () => void;
}

/** Browse or search Google Drive for a folder, then pick it (or the folder you're in). */
export function FolderPicker({ title, description, onPick, onClose }: Props) {
  const [trail, setTrail] = useState<DriveFolder[]>([]);
  const [query, setQuery] = useState("");
  const here = trail[trail.length - 1];
  const folders = useQuery({
    queryKey: ["settings-drive-folders", query.trim() || here?.id || "root"],
    queryFn: () => (query.trim() ? searchFolders(query.trim()) : browseFolders(here?.id)),
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!here} onClick={() => here && onPick(here)}>
            {here ? `Use ${here.name}` : "Open a folder to use it"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2">
        <SearchInput value={query} onChange={setQuery} placeholder="Search your Drive folders" aria-label="Search Drive folders" />
        {!query ? (
          <nav aria-label="Folder path" className="flex flex-wrap items-center gap-1 text-xs text-fg-muted">
            <button type="button" className="hover:text-fg" onClick={() => setTrail([])}>
              My Drive
            </button>
            {trail.map((folder, index) => (
              <span key={folder.id} className="inline-flex items-center gap-1">
                <ChevronRight aria-hidden className="size-3" />
                <button type="button" className="hover:text-fg" onClick={() => setTrail(trail.slice(0, index + 1))}>
                  {folder.name}
                </button>
              </span>
            ))}
          </nav>
        ) : null}
        {folders.isLoading ? (
          <Skeleton className="h-40" />
        ) : folders.error ? (
          <ErrorState title="Couldn't read your Drive" description="Reconnect your Gmail if Drive access is missing." />
        ) : !folders.data?.folders.length ? (
          <EmptyState title="No folders here" description={query ? "Try another name." : "Pick this folder, or go back up."} />
        ) : (
          <ul className="max-h-72 divide-y divide-line-subtle overflow-y-auto rounded-md border border-line">
            {folders.data.folders.map((folder) => (
              <li key={folder.id} className="flex items-center gap-2 px-3 py-2 text-sm">
                <Folder aria-hidden className="size-4 text-fg-muted" />
                <button
                  type="button"
                  className="min-w-0 flex-1 truncate text-left text-fg hover:underline"
                  onClick={() => {
                    setQuery("");
                    setTrail(query ? [folder] : [...trail, folder]);
                  }}
                >
                  {folder.name}
                </button>
                <Button size="xs" variant="ghost" onClick={() => onPick(folder)}>
                  Use
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
