import { isNewFlowPiece } from "../pieces/newFlowFlag";

/** Which editor opens. The PIECE's own Editor choice decides (Rich text or Plain); only when it says "the channel's setting" does the plain-text default apply, and only to LinkedIn and founder posts (the newsletter keeps the full rich editor, like a blog) (by kind or channel name), never to a blog piece that happens to have the kind "post". */
export function wantsRich(piece: { editor?: string | null; kind: string; channel?: string | null; new_flow?: boolean; rich_editor?: boolean }): boolean {
  if (!isNewFlowPiece(piece)) return false;
  if (piece.editor === "rich") return true;
  if (piece.editor === "plain") return false;
  return !(piece.kind === "founder_post" || /linkedin/i.test(piece.channel ?? ""));
}
