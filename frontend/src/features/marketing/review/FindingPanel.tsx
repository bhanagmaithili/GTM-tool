import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Tag, type TagColor } from "@/shared/ui";

/** The audit finding a Website fix was made from (gtm/modules/content/site_fix_schemas.py); not in the generated type until it is regenerated. */
export interface FindingExtras {
  finding?: { id: string; title: string; detail: string | null; url: string | null; status: "open" | "fixed" | "dismissed" | "unknown"; severity: string | null; resolved_by_audit: boolean } | null;
}

const STATUS: Record<string, { label: string; color: TagColor }> = {
  open: { label: "Finding open", color: "amber" },
  fixed: { label: "Finding fixed", color: "green" },
  dismissed: { label: "Finding dismissed", color: "gray" },
  unknown: { label: "Finding not readable", color: "gray" },
};

/** What the audit found, on a Website fix: the finding, the page it is about (a link only for an http or https address), and 'Resolved by audit' when the audit closed the piece. Read-only. */
export function FindingPanel({ piece }: { piece: ContentPieceDetail }) {
  const finding = (piece as ContentPieceDetail & FindingExtras).finding;
  if (!finding) return null;
  const state = STATUS[finding.status] ?? STATUS.unknown;
  const web = finding.url && /^https?:\/\//i.test(finding.url) ? finding.url : null;
  return (
    <section aria-label="Audit finding" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
        Audit finding <Tag color={state.color}>{state.label}</Tag>
        {finding.resolved_by_audit ? <Tag color="green">Resolved by audit</Tag> : null}
      </h3>
      <p className="text-sm font-medium">{finding.title}</p>
      {finding.detail ? <p className="whitespace-pre-wrap text-sm text-fg-muted">{finding.detail}</p> : null}
      {web ? (
        <a href={web} target="_blank" rel="noreferrer" className="text-sm text-accent underline">
          Open the page
        </a>
      ) : null}
      {finding.resolved_by_audit ? <p className="text-sm text-fg-muted">A later audit no longer finds this, so the fix was closed. Nothing was published or sent.</p> : null}
    </section>
  );
}
