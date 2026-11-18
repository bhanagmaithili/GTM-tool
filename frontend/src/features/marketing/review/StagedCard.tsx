import type { ReactNode } from "react";

import { useRefreshContentPiecePublishStatus } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { utc } from "./utcTime";
import { Button, Tag } from "@/shared/ui";

type Publish = NonNullable<ContentPieceDetail["publish"]>;
interface Props {
  pieceId: string;
  publish: Publish;
  busy: boolean;
  run: (action: () => Promise<unknown>, done: string) => Promise<void>;
  /** Extra lines the panel adds below (blocked reasons, Send again). */
  children?: ReactNode;
}

/** The card for a page that is on the website staging area. A team member deploys it in Framer (a task on their My day); the CRM sees it go live by itself, or on Refresh status. There is no Promote here. */
export function StagedCard({ pieceId, publish, busy, run, children }: Props) {
  const refresh = useRefreshContentPiecePublishStatus();
  const live = publish.state === "live";
  const link = live ? publish.live_url : publish.staging_url;
  return (
    <section aria-label="Staged - ready to go live" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
        {live ? "Live on the website" : "Staged - ready to go live"}
        <Tag color={live ? "green" : "teal"}>{live ? "Live" : "Staged"}</Tag>
      </h3>
      <p className="text-sm text-fg-muted">
        {live
          ? "The website shows it live. It is marked posted."
          : "A copy is on the website staging area. A team member deploys it in Framer after a look at the copy (the task is on the website owner's My day). The CRM marks it live when the website shows it, and the task closes by itself."}
      </p>
      {link ? (
        <a className="break-all text-sm text-brand underline" href={link} target="_blank" rel="noreferrer">
          {live ? "Open the live page" : "Open the staged page"}
        </a>
      ) : null}
      {publish.state === "edited" ? <p className="text-sm text-fg-muted">The staged copy was changed on the website since it was sent.</p> : null}
      {publish.checked_at ? <p className="text-xs text-fg-muted">Last checked {formatDateTime(utc(publish.checked_at))}</p> : null}
      {publish.can_refresh ? (
        <div>
          <Button disabled={busy || refresh.isPending} onClick={() => void run(() => refresh.mutateAsync({ pieceId }), "Checked the website")}>
            Refresh status
          </Button>
        </div>
      ) : null}
      {children}
    </section>
  );
}
