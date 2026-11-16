import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useEventLogisticsReadLogistics } from "@/shared/api/generated/event-logistics/event-logistics";
import { getBriefPackDraftsQueryKey, runBriefPack, useBriefPackDrafts } from "@/shared/api/generated/events-during/events-during";
import { formatRelative } from "@/shared/lib/format";
import { Badge, EmptyState, Select } from "@/shared/ui";
import { SlotButton } from "./SlotRun";

/** Brief packs for the people going: ask the agent for one per traveller. Each is stored as a draft to read here; nothing is sent to anyone. */
export function BriefPackSection({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data: logistics } = useEventLogisticsReadLogistics(eventId);
  const { data: drafts } = useBriefPackDrafts(eventId);
  const [traveller, setTraveller] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: getBriefPackDraftsQueryKey(eventId) });
  const travellers = logistics?.travellers ?? [];
  return (
    <div className="flex min-w-0 flex-col gap-3" data-tour="event-brief-pack">
      <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <Select aria-label="Traveller for the brief pack" value={traveller} onChange={(event) => setTraveller(event.target.value)} className="w-full sm:w-auto sm:min-w-56">
          <option value="">Everyone going</option>
          {travellers.map((one) => <option key={one.id} value={one.user.id}>{one.user.name}</option>)}
        </Select>
        <SlotButton slot="events.brief_pack" run={() => runBriefPack(eventId, traveller ? { traveller_id: traveller } : {})} refresh={refresh} note="Asked. The draft shows below when it is ready.">Make brief pack</SlotButton>
      </div>
      {!drafts?.length ? (
        <EmptyState title="No brief packs yet" description="A brief pack is stored as a draft here. Nothing is sent." />
      ) : (
        <ul className="flex min-w-0 flex-col gap-2">
          {drafts.map((draft) => (
            <li key={draft.id} className="min-w-0 rounded-md border border-line p-3 text-sm">
              <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                <span className="min-w-0 font-medium break-words text-fg">{draft.title ?? "Brief pack"}</span>
                <Badge>{draft.status === "draft" ? "Draft: not sent" : draft.status}</Badge>
                <span className="text-xs text-fg-muted">{formatRelative(draft.created_at)}</span>
              </div>
              <details className="mt-1.5">
                <summary className="min-h-9 cursor-pointer py-1 text-fg-muted">Read it</summary>
                <div className="flex min-w-0 flex-col gap-2">
                  {draft.sections.map((section, index) => (
                    <div key={index} className="min-w-0">
                      <h4 className="font-medium break-words text-fg">{String(section.title ?? "")}</h4>
                      <p className="break-words whitespace-pre-line text-fg-muted">{String(section.body ?? "")}</p>
                    </div>
                  ))}
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
