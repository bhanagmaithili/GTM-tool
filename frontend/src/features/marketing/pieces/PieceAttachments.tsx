import { useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useRef, useState } from "react";

import { apiBlob } from "@/shared/api/http";
import { getGetContentPieceQueryKey, getListPieceFilesQueryKey, useAddPieceFile, useGetPieceFilesUsage, useListPieceFiles, useRemovePieceFile, useSetPieceCover } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail, PieceFile } from "@/shared/api/generated/model";
import { downloadBlob } from "@/shared/lib/csv";
import { useCan } from "@/shared/session/me";
import { Button, toast } from "@/shared/ui";
import { MAX_FILES, refusal, sizeWords } from "./attachmentRules";
import { onNewFlow } from "./newFlowFlag";

const ACCEPT = "image/png,image/jpeg,image/webp,application/pdf,.png,.jpg,.jpeg,.webp,.pdf";
const asUpload = (file: File) => file as unknown as string;
const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through. Nothing was changed.");

function Row({ item, piece, canChange, onCover, onRemove }: { item: PieceFile; piece: string; canChange: boolean; onCover: () => void; onRemove: () => void }) {
  const [asking, setAsking] = useState(false);
  const open = async () => {
    try {
      downloadBlob(item.name, await apiBlob(item.url));
    } catch (error) {
      say(error);
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-2 text-sm" data-piece={piece}>
      <button type="button" className="text-brand underline" onClick={() => void open()}>
        {item.name}
      </button>
      <span className="text-fg-muted">
        {item.kind === "pdf" ? "PDF" : "Image"}, {sizeWords(item.size)}
      </span>
      {item.is_cover ? <span className="rounded border px-1 text-xs">Cover</span> : null}
      {canChange && item.kind === "image" && !item.is_cover ? (
        <Button size="sm" variant="ghost" onClick={onCover}>
          Use as cover
        </Button>
      ) : null}
      {canChange && !asking ? (
        <Button size="sm" variant="ghost" onClick={() => setAsking(true)}>
          Remove
        </Button>
      ) : null}
      {canChange && asking ? (
        <span role="alert" className="flex items-center gap-1">
          Remove {item.name}?
          <Button size="sm" variant="danger" onClick={onRemove}>
            Yes, remove
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
            No
          </Button>
        </span>
      ) : null}
    </li>
  );
}

/** A piece's files (images and PDFs): upload or drop, download, remove, choose the cover. New flow only. Files are for the person: nothing here posts or sends them anywhere. */
export function PieceAttachments({ piece }: { piece: ContentPieceDetail }) {
  const on = onNewFlow(piece);
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const admin = useCan("marketing_admin");
  const files = useListPieceFiles(piece.id, { query: { enabled: on, staleTime: 10_000 } });
  const usage = useGetPieceFilesUsage({ query: { enabled: on && admin, staleTime: 60_000 } });
  const add = useAddPieceFile();
  const remove = useRemovePieceFile();
  const cover = useSetPieceCover();
  if (!on) return null;
  const list = files.data?.files ?? [];
  const canChange = files.data?.can_change ?? false;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getListPieceFilesQueryKey(piece.id) }).then(() => queryClient.invalidateQueries({ queryKey: getGetContentPieceQueryKey(piece.id) }));
  const send = async (picked: File[]) => {
    let have = list.length;
    const said: string[] = [];
    let added = 0;
    for (const file of picked) {
      const why = refusal(file, have);
      if (why) {
        toast.error(why);
        said.push(`${file.name}: ${why}`);
        continue;
      }
      try {
        await add.mutateAsync({ pieceId: piece.id, data: { file: asUpload(file) } });
        have += 1;
        added += 1;
      } catch (error) {
        say(error);
        said.push(`${file.name}: ${error instanceof Error ? error.message : "That didn't go through."}`);
      }
    }
    if (added) toast.success(`Added ${added} file${added === 1 ? "" : "s"}`);
    setResult(said.length ? { ok: false, text: said.join(" ") } : picked.length ? { ok: true, text: `Added ${added} file${added === 1 ? "" : "s"}.` } : null); // stays on the page: a toast alone is easy to miss
    refresh();
  };
  return (
    <section aria-label="Attachments" className="flex flex-col gap-2">
      <h4 className="text-sm font-medium">Attachments</h4>
      {canChange ? (
        <div
          role="group"
          aria-label="Add files"
          className={`flex items-center gap-2 rounded-md border border-dashed p-3 text-sm ${over ? "bg-surface-muted" : ""}`}
          onDragOver={(event) => {
            event.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setOver(false);
            void send(Array.from(event.dataTransfer.files));
          }}
        >
          <input ref={input} type="file" accept={ACCEPT} multiple hidden aria-label="Choose files" onChange={(event) => { void send(Array.from(event.target.files ?? [])); event.target.value = ""; }} />
          <Button size="sm" variant="secondary" disabled={add.isPending} onClick={() => input.current?.click()}>
            <FileUp /> Add files
          </Button>
          <span className="text-fg-muted">or drop them here. PNG, JPEG, WebP or PDF, up to 5 MB each, {MAX_FILES} at most.</span>
        </div>
      ) : null}
      {result ? <p role={result.ok ? "status" : "alert"} className={`text-sm ${result.ok ? "text-fg-muted" : "text-danger"}`}>{result.text}</p> : null}
      {list.length === 0 ? <p className="text-sm text-fg-muted">No files yet.</p> : null}
      <ul className="flex flex-col gap-1">
        {list.map((item) => (
          <Row key={item.id} item={item} piece={piece.id} canChange={canChange}
            onCover={() => void cover.mutateAsync({ pieceId: piece.id, data: { file_id: item.id } }).then(refresh, say)}
            onRemove={() => void remove.mutateAsync({ pieceId: piece.id, fileId: item.id }).then(refresh, say)} />
        ))}
      </ul>
      {admin && usage.data ? <p className="text-xs text-fg-muted">All pieces together hold {usage.data.files} files, {sizeWords(usage.data.bytes)}.</p> : null}
      <p className="text-xs text-fg-muted">Files stay here for people to download. Nothing sends or posts them.</p>
    </section>
  );
}
