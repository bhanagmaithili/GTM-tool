import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useEffect, useRef } from "react";

import {
  getListProspectEnrichmentRunsQueryKey,
  useEnrichProspect,
  useListProspectEnrichmentRuns,
} from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { formatRelative, humanize } from "@/shared/lib/format";
import { useInTeam } from "@/shared/session/me";
import { Button, Spinner, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

/** The latest contact enrichment, polled while it runs, with a button to run it again. */
export function ProspectEnrichment({ prospectId, canEdit }: { prospectId: string; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshProspects();
  // Enrichment spends provider credits and is the team's (the agency is refused it).
  const inTeam = useInTeam();
  const runs = useListProspectEnrichmentRuns(prospectId, {
    query: {
      enabled: inTeam,
      refetchInterval: (query) => {
        const latest = query.state.data?.[0];
        return latest && (latest.status === "queued" || latest.status === "running") ? 2000 : false;
      },
    },
  });
  const latest = runs.data?.[0];
  const active = latest?.status === "queued" || latest?.status === "running";

  // When a run finishes, reload the record so the new values and history show.
  const previous = useRef(latest?.status);
  useEffect(() => {
    if (previous.current && previous.current !== latest?.status && latest && !active) {
      refresh(prospectId);
      if (latest.status === "succeeded") {
        toast.success(
          latest.fields_updated.length
            ? `Found ${latest.fields_updated.map(humanize).join(", ").toLowerCase()}`
            : "Enrichment finished; nothing new to add",
        );
      }
    }
    previous.current = latest?.status;
  }, [active, latest, prospectId, refresh]);

  const enrich = useEnrichProspect({
    mutation: {
      onSuccess: () => void queryClient.invalidateQueries({ queryKey: getListProspectEnrichmentRunsQueryKey(prospectId) }),
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't start enrichment"),
    },
  });

  if (!inTeam) return null;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="text-fg-muted">
        {!latest ? (
          "Not enriched from a provider yet. Enrichment finds a work email, phone, title and LinkedIn, and never overwrites what you typed."
        ) : active ? (
          <span className="inline-flex items-center gap-1.5">
            <Spinner className="h-3.5 w-3.5" /> Enriching from {humanize(latest.source)}…
          </span>
        ) : latest.status === "failed" ? (
          <span className="text-danger">Last run failed: {latest.error}</span>
        ) : (
          <span>
            Last enriched {formatRelative(latest.finished_at ?? latest.created_at)} from {humanize(latest.source)}
            {latest.fields_updated.length ? ` · ${latest.fields_updated.map(humanize).join(", ")}` : " · no changes"}
          </span>
        )}
      </div>
      {canEdit ? (
        <Button size="sm" loading={enrich.isPending} disabled={active} onClick={() => enrich.mutate({ prospectId })} className="self-start">
          <RefreshCw /> {latest ? "Enrich again" : "Enrich now"}
        </Button>
      ) : null}
    </div>
  );
}
