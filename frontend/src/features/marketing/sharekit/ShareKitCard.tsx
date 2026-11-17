import { Check, Copy, Link2 } from "lucide-react";

import type { ShareKitItem } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";

/** One item of the kit: the text to copy, the viewer's own tracked link, and I shared it. Read-only for staff; the editor's buttons come from the parent. */
export function ShareKitCard({ item, busy, onCopy, onShared, children }: { item: ShareKitItem; busy: boolean; onCopy: (what: "text" | "link") => void; onShared: () => void; children?: React.ReactNode }) {
  return (
    <li className="flex flex-col gap-2 px-4 py-3" data-testid="share-kit-item">
      <span className="flex flex-wrap items-center gap-2">
        <span className="font-medium break-words">{item.title}</span>
        {item.status === "archived" ? <Tag color="gray">Archived</Tag> : null}
        {item.chat_posted_at ? <Tag color="green">Posted to {item.chat_space_name ?? "Chat"}, {formatDate(item.chat_posted_at)}</Tag> : null}
      </span>
      <p className="rounded-md bg-surface-raised px-3 py-2 text-sm whitespace-pre-wrap break-words">{item.text || "No text."}</p>
      {item.my_link ? (
        <span className="flex items-start gap-1 text-sm text-fg-muted">
          <Link2 className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span className="min-w-0 break-all">Your link: {item.my_link}</span>
        </span>
      ) : null}
      <span className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => onCopy("text")}>
          <Copy /> Copy text
        </Button>
        {item.my_link ? (
          <Button size="sm" onClick={() => onCopy("link")}>
            <Link2 /> Copy my link
          </Button>
        ) : null}
        {item.status === "live" ? (
          item.i_shared ? (
            <span className="inline-flex items-center gap-1 text-sm text-fg-muted">
              <Check className="size-4" aria-hidden /> You said you shared it
            </span>
          ) : (
            <Button size="sm" variant="primary" disabled={busy} onClick={onShared}>
              I shared it
            </Button>
          )
        ) : null}
        {children}
      </span>
    </li>
  );
}
