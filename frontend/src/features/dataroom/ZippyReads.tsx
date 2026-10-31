import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";

import { getGetDataRoomKnowledgeQueryKey, useGetDataRoomKnowledge } from "@/shared/api/generated/knowledge/knowledge";
import { readDataRoom } from "@/shared/api/legacyIntegrations";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { useCan } from "@/shared/session/me";
import { Button, toast } from "@/shared/ui";

const READING_FOR = 3 * 60_000;

/** What Zippy has read here, so the team knows it can ask about any deck or video; whoever keeps team knowledge can have it read again now. */
export function ZippyReads() {
  const queryClient = useQueryClient();
  const canRead = useCan("manage_knowledge");
  const [readingSince, setReadingSince] = useState<number | null>(null);
  const reading = readingSince !== null && Date.now() - readingSince < READING_FOR;
  const status = useGetDataRoomKnowledge({ query: { staleTime: 60_000, refetchInterval: reading ? 5_000 : false } });
  const s = status.data;
  if (!s) return null;

  const read = async () => {
    try {
      await readDataRoom();
      setReadingSince(Date.now());
      toast.success("Zippy is reading the Data room. It takes a minute or two.");
      void queryClient.invalidateQueries({ queryKey: getGetDataRoomKnowledgeQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Zippy couldn't start reading the Data room");
    }
  };

  return (
    <div className="flex flex-col gap-1 rounded-lg border border-line bg-surface-raised px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Sparkles aria-hidden className="size-3.5 text-fg-muted" />
        <span className="text-fg">
          {s.assets
            ? `Zippy has read ${formatNumber(s.assets)} decks, docs and videos here (${formatNumber(s.files_read)} files, ${formatNumber(s.words)} words), so you can ask it about any of them.`
            : "Zippy hasn't read the Data room yet."}
        </span>
        {s.synced_at ? <span className="text-xs text-fg-muted">Updated {formatRelative(s.synced_at)}</span> : null}
        {canRead ? (
          <Button size="sm" variant="ghost" className="ml-auto" loading={reading} onClick={() => void read()}>
            <RefreshCw /> {reading ? "Reading…" : s.assets ? "Read it again" : "Read it now"}
          </Button>
        ) : null}
      </div>
      {/* How to fix a sheet is for whoever keeps team knowledge; everyone else only needs to know some items aren't read. */}
      {canRead ? (
        s.problems.map((problem) => (
          <p key={`${problem.title}-${problem.error}`} className="text-xs text-warning">
            {problem.title}: {problem.error}
          </p>
        ))
      ) : s.problems.length ? (
        <p className="text-xs text-fg-muted">
          Zippy couldn't open {s.problems.length === 1 ? "one item" : `${formatNumber(s.problems.length)} items`} here yet, so it can't answer about {s.problems.length === 1 ? "it" : "them"}.
        </p>
      ) : null}
    </div>
  );
}
