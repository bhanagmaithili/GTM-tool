import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from "react";

import { getListPieceFilesQueryKey, listPieceFiles } from "@/shared/api/generated/content/content";
import { apiBlob } from "@/shared/api/http";
import { CRM_FILE, type ResolveImage } from "../pieces/crmImage";

const Ctx = createContext<ResolveImage | null>(null);

/** A piece's own files as images: `crm-file:<id>` is looked up in the piece's file list and fetched with the person's session into a blob URL (cached for the page's life, freed when it closes). No public address, no token in an address. */
export function CrmImages({ pieceId, children }: { pieceId: string; children: ReactNode }) {
  const client = useQueryClient();
  const resolve = useMemo<ResolveImage>(() => {
    const cache = new Map<string, Promise<string | null>>();
    return (src) => {
      const id = CRM_FILE.exec(src)?.[1];
      if (!id) return Promise.resolve(/^https:\/\/\S+$/i.test(src) ? src : null);
      if (!cache.has(id)) {
        cache.set(id, (async () => {
          const files = await client.fetchQuery({ queryKey: getListPieceFilesQueryKey(pieceId), queryFn: () => listPieceFiles(pieceId), staleTime: 10_000 });
          const file = files.files.find((f) => f.id === id && f.kind === "image");
          return file ? URL.createObjectURL(await apiBlob(file.url)) : null;
        })().catch(() => null));
      }
      return cache.get(id)!;
    };
  }, [client, pieceId]);
  return <Ctx.Provider value={resolve}>{children}</Ctx.Provider>;
}
export const useResolveImage = () => useContext(Ctx);

/** One image of a read-only draft: loading, then the picture, or a plain "Image not found" box. */
export function CrmImage({ src, alt }: { src: string; alt: string }) {
  const resolve = useContext(Ctx);
  const [url, setUrl] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void (resolve ? resolve(src) : Promise.resolve(/^https:\/\/\S+$/i.test(src) ? src : null)).then((u) => live && setUrl(u), () => live && setUrl(null));
    return () => { live = false; };
  }, [resolve, src]);
  if (url === undefined) return <span className="inline-block h-24 w-40 animate-pulse rounded bg-surface-muted" aria-label="Loading image" />;
  if (url === null) return <span className="inline-block rounded border border-dashed border-line px-2 py-1 text-sm text-fg-muted">Image not found{alt ? `: ${alt}` : ""}</span>;
  return <img src={url} alt={alt} className="h-auto max-w-full rounded" onError={() => setUrl(null)} />;
}
