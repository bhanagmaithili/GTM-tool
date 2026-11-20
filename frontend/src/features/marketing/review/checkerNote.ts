import type { ContentPieceDetail } from "@/shared/api/generated/model";

type Fix = { fix?: string; issue?: string; rule?: string };

/** The send-back note, prefilled with the Checker's fixes: "Send back: (1) ... (2) ...". Editable. Empty when the Checker gave no fix (or the viewer cannot send it back). */
export function sendBackNote(piece: ContentPieceDetail): string {
  if (!piece.can_review) return "";
  const rows = (piece.check_rows ?? []).filter((row) => row.result === "fail" || row.result === "warn").flatMap((row) => (row.flags ?? []).map((flag) => flag.fix || flag.issue));
  const fixes = (rows.length ? rows : (piece.check_issues ?? []).map((issue: Fix) => issue.fix || issue.rule || "")).map((text) => (text ?? "").trim()).filter(Boolean);
  return fixes.length ? `Send back: ${fixes.map((text, index) => `(${index + 1}) ${text}`).join(" ")}` : "";
}
