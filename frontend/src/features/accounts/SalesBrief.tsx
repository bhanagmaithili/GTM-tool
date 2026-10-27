import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, FileText, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";

import { SectionCards } from "@/features/meetings/BriefSections";
import { sectionsOf } from "@/features/meetings/briefText";
import { getGetAccountBriefQueryKey, useGetAccountBrief } from "@/shared/api/generated/accounts/accounts";
import { isApiError } from "@/shared/api/http";
import { writeAccountBrief } from "@/shared/api/legacyAccounts";
import { formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, Skeleton, Tooltip, toast } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

// Snapshot and why now first; the rest on request, so the committee stays in view.
const FIRST = 2;
const AI_COST = "Uses AI: one call. The whole team sees the result.";

/** The AI's one-page read for the next call: snapshot, why now, who to engage, Beacon's angle, risks. Kept for the team. */
export function SalesBrief({ account, canWrite }: { account: { id: string; name: string }; canWrite: boolean }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const [showAll, setShowAll] = useState(false);
  const brief = useGetAccountBrief(account.id);
  const write = useMutation({
    mutationFn: () => writeAccountBrief(account.id),
    onSuccess: (written) => {
      queryClient.setQueryData(getGetAccountBriefQueryKey(account.id), written);
      // Keeping the brief changes the account's version; reload it so inline edits don't clash.
      refresh(account.id);
      toast.success("Sales brief written");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't write the brief"),
  });

  if (brief.isLoading) return <Skeleton className="h-16" />;
  const b = brief.data;
  if (!b) {
    if (!canWrite) return null;
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-line px-4 py-3 text-sm">
        <FileText aria-hidden className="size-5 text-accent" />
        <span className="min-w-0 flex-1 basis-64 text-fg-muted">
          No sales brief yet. AI can write a one-page read for your next call (snapshot, why now, who to engage, Beacon's angle, risks) from the research, the news and
          the people here.
        </span>
        <Tooltip content={AI_COST}>
          <Button size="sm" loading={write.isPending} onClick={() => write.mutate()}>
            <Sparkles /> {write.isPending ? "Writing, about 30 seconds" : "Write the brief"}
          </Button>
        </Tooltip>
      </div>
    );
  }

  const sections = sectionsOf(b.text, { fallback: "Brief" });
  const shown = showAll ? sections : sections.slice(0, FIRST);
  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2">
            <span className="inline-flex items-center gap-2">
              <FileText aria-hidden className="size-4 text-fg-muted" /> Sales brief
            </span>
            <span className="text-xs font-normal text-fg-subtle">
              {[b.generated_by ? `by ${b.generated_by}` : "", b.generated_at ? formatRelative(b.generated_at) : ""].filter(Boolean).join(" · ")}
            </span>
          </span>
        }
        actions={
          <div className="flex items-center gap-1">
            <Button size="sm" variant="ghost" onClick={() => void navigator.clipboard.writeText(b.text).then(() => toast.success("Brief copied"))}>
              <Copy /> Copy
            </Button>
            {canWrite ? (
              <Tooltip content={AI_COST}>
                <Button size="sm" variant="ghost" loading={write.isPending} onClick={() => write.mutate()}>
                  <RefreshCw /> Rewrite
                </Button>
              </Tooltip>
            ) : null}
          </div>
        }
      />
      <CardBody className="flex flex-col gap-2">
        <SectionCards sections={shown} />
        {sections.length > FIRST ? (
          <Button size="sm" variant="ghost" className="self-start" onClick={() => setShowAll(!showAll)}>
            {showAll ? "Show less" : `Show the full brief (${sections.length - FIRST} more)`}
          </Button>
        ) : null}
      </CardBody>
    </Card>
  );
}
