import { useListPieceFiles } from "@/shared/api/generated/content/content";
import { RichTextField } from "../pieces/RichTextField";
import type { MarkState } from "../pieces/commentMarks";
import { useResolveImage } from "./CrmImages";

/** The piece's rich draft field with the piece's own images: it can pick one of the piece's image files and shows them. (Loaded lazily by the piece page, like the editor itself.) */
export default function PieceRichField({ pieceId, label, value, onChange, marks }: { pieceId: string; label: string; value: string; onChange: (markdown: string) => void; marks?: MarkState }) {
  const resolve = useResolveImage();
  const files = useListPieceFiles(pieceId, { query: { staleTime: 10_000 } }).data?.files ?? [];
  return <RichTextField label={label} value={value} onChange={onChange} marks={marks} resolveImage={resolve ?? undefined} imageFiles={files.filter((f) => f.kind === "image").map((f) => ({ id: f.id, name: f.name }))} />;
}
