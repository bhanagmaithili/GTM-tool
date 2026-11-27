import { useQuery } from "@tanstack/react-query";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { apiFetch } from "@/shared/api/http";
import { Tag, type TagColor } from "@/shared/ui";

export interface BriefCheckRowView {
  key: string;
  label: string;
  status: "pass" | "warn" | "na";
  detail: string;
}
export interface BriefCheckView {
  has_brief: boolean;
  summary: string;
  rows: BriefCheckRowView[];
  guide: string[];
}

const STATUS: Record<string, { color: TagColor; text: string }> = { pass: { color: "green", text: "Met" }, warn: { color: "amber", text: "Check" }, na: { color: "gray", text: "Nothing to check" } };

/** Did the draft meet the brief it was written from: length, the keywords (by the Keyword Inclusion Guide) and the call to action. It warns and blocks nothing; presence and counts only, never quality. */
export function BriefCheckPanel({ piece }: { piece: ContentPieceDetail }) {
  const check = useQuery({ queryKey: ["brief-check", piece.id, piece.title, piece.body?.length ?? 0], queryFn: () => apiFetch<BriefCheckView>(`/api/v2/content-pieces/${piece.id}/brief-check`, { method: "GET" }), staleTime: 15_000 });
  const data = check.data;
  if (!data || !data.rows.length) return data ? <p className="text-xs text-fg-muted">{data.summary}</p> : null;
  return (
    <section aria-label="Brief check" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-sm font-semibold">Brief check</h3>
        <span className="text-xs text-fg-muted">{data.summary} Warnings only: nothing is blocked.</span>
      </div>
      <ul className="flex flex-col gap-1.5">
        {data.rows.map((row) => (
          <li key={row.key} className="flex flex-wrap items-baseline gap-x-2 text-sm">
            <Tag color={STATUS[row.status]?.color ?? "gray"}>{STATUS[row.status]?.text ?? row.status}</Tag>
            <span className="font-medium">{row.label}</span>
            <span className="text-xs text-fg-muted">{row.detail}</span>
          </li>
        ))}
      </ul>
      <details className="text-xs text-fg-muted">
        <summary className="cursor-pointer">Keyword Inclusion Guide</summary>
        <ul className="mt-1 list-disc pl-5">
          {data.guide.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
