import { Download } from "lucide-react";

import type { SendLimits, SendOverview } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Input, Textarea } from "@/shared/ui";
import { SettingRow } from "@/features/settings/ui/SettingsCard";

const VERSION = /^\d+\.\d+\.\d+$/;

function newer(version: string | null | undefined, than: string | null | undefined): boolean {
  const parts = (text: string | null | undefined) => (text && VERSION.test(text) ? text.split(".").map(Number) : null);
  const a = parts(version);
  const b = parts(than);
  if (!a || !b) return false;
  const at = a.findIndex((part, index) => part !== b[index]);
  return at >= 0 && a[at] > b[at];
}

interface Props {
  view: SendOverview;
  draft: SendLimits;
  patch: (change: Partial<SendLimits>) => void;
  editable: boolean;
}

/** Where every rep downloads Watchtower, which version that file is, and what's new in it (spec 42.4). The one place the link is set. */
export function WatchtowerDownloadRows({ view, draft, patch, editable }: Props) {
  const saved = view.download_saved_by && view.download_saved_at ? `Saved by ${view.download_saved_by.name} ${formatRelative(view.download_saved_at)}.` : null;
  return (
    <>
      <SettingRow label="Watchtower download link" description="A Google Drive file link. The file must be shared with Beacon.li (anyone at Beacon with the link) or reps can't download it.">
        <span className="flex flex-col items-end gap-1.5">
          <Input aria-label="Watchtower download link" value={draft.download_link ?? ""} disabled={!editable} placeholder="https://drive.google.com/file/d/…" onChange={(event) => patch({ download_link: event.target.value })} className="w-72 max-w-full" />
          {view.download_url ? (
            <Button asChild size="sm" variant="ghost">
              <a href={view.download_url} rel="noreferrer">
                <Download aria-hidden /> Try the download
              </a>
            </Button>
          ) : null}
          {saved ? <span className="text-xs text-fg-muted">{saved}</span> : null}
        </span>
      </SettingRow>
      <SettingRow label="Version of that file" description="Reps on an older one see that a newer version is out, with Download.">
        <span className="flex flex-col items-end gap-1.5">
          <Input aria-label="Version of the download" value={draft.download_version ?? ""} disabled={!editable} placeholder="0.3.4" onChange={(event) => patch({ download_version: event.target.value.trim() || null })} className="w-28" />
          {editable && newer(draft.download_version, draft.min_version) ? (
            <Button size="sm" variant="secondary" onClick={() => patch({ min_version: draft.download_version ?? draft.min_version })}>
              Make {draft.download_version} the minimum
            </Button>
          ) : null}
        </span>
      </SettingRow>
      <SettingRow label="What's new in it" description="One or two lines. Reps see it beside Download.">
        <Textarea aria-label="What's new in the download" value={draft.download_notes ?? ""} disabled={!editable} maxLength={300} rows={2} onChange={(event) => patch({ download_notes: event.target.value || null })} className="w-72 max-w-full" />
      </SettingRow>
    </>
  );
}
