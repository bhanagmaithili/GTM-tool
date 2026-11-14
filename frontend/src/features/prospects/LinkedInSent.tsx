import type { ReactNode } from "react";

import { useGetContactLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { formatDateTime } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";

const KIND: Record<string, string> = { connect: "Request", message: "Message" };

/** The exact words the rep sent or has waiting to send, in its own row, and "Replied" once they have. Nothing at all until there's something to show. */
export function LinkedInSent({ prospectId, row }: { prospectId: string; row: (words: ReactNode) => ReactNode }) {
  const query = useGetContactLinkedinSend(prospectId, { query: { staleTime: 60_000 } });
  const view = query.data;
  if (!view || (view.status !== "replied" && !view.steps.length)) return null;
  return row(
    <div className="flex min-w-0 flex-col gap-2 text-sm">
      {view.status === "replied" ? (
        <Tag color="green" className="self-start">
          {view.label}
        </Tag>
      ) : null}
      {view.steps.map((step) => (
        <div key={`${step.approved_at}-${step.kind}`} className="min-w-0">
          <p className="text-xs text-fg-muted">
            {KIND[step.kind] ?? step.kind} · {step.sent_at ? `sent ${formatDateTime(step.sent_at)}` : step.status === "approved" || step.status === "picked" ? "to send on LinkedIn, then Mark sent" : step.status.replace(/_/g, " ")}
          </p>
          <p className="break-words whitespace-pre-wrap text-fg">{step.text || "No note"}</p>
        </div>
      ))}
    </div>,
  );
}
