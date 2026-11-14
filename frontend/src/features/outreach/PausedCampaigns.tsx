import { Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { PauseView } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";
import { ResumeCampaignDialog } from "./PauseDialogs";
import { personHref } from "@/shared/session/workspaceHref";

/** Campaigns this rep has paused, and why. Their held steps wait here rather than among what's due. */
export function PausedCampaigns({ paused, onChanged }: { paused: PauseView[]; onChanged: () => void }) {
  const [resuming, setResuming] = useState<PauseView | null>(null);
  if (!paused.length) return null;
  return (
    <section aria-label="Paused" className="flex flex-col gap-2" data-tour="review-paused">
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
        Paused <Tag className="tabular-nums">{paused.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">
        {paused.map((item, index) => (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
            <span className="min-w-0 flex-1 basis-56">
              <Link to={personHref(item.contact_id)} className="font-medium break-words text-fg hover:underline" target="_blank" rel="noopener noreferrer" onClick={(event) => event.stopPropagation()}>
                {item.contact_name}
              </Link>
              {item.company_name ? <span className="text-fg-muted"> at {item.company_name}</span> : null}
              <span className="block break-words text-xs text-fg-muted">
                {item.reason_label}: {item.comment}
              </span>
              {item.resume_on ? <span className="block text-xs text-fg-muted">Back to you on {formatDate(item.resume_on)}</span> : null}
              {item.review_status === "pending" ? <span className="block text-xs text-fg-muted">Waiting for Annie&apos;s review</span> : item.review_status === "approved" ? <span className="block text-xs text-fg-muted">Approved{item.review_note ? `: ${item.review_note}` : ""}</span> : null}
            </span>
            <Button size="sm" data-tour={`resume-${index}`} onClick={() => setResuming(item)}>
              <Play aria-hidden className="size-3.5" /> Resume
            </Button>
          </li>
        ))}
      </ul>
      {resuming ? (
        <ResumeCampaignDialog
          pauseId={resuming.id}
          name={resuming.contact_name}
          onClose={() => setResuming(null)}
          onDone={() => {
            setResuming(null);
            onChanged();
          }}
        />
      ) : null}
    </section>
  );
}
