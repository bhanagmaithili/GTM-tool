import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { getGetDealCycleCountQueryKey, getGetDealCycleReviewQueryKey, getGetIgnoredNudgesQueryKey, restoreIgnoredNudge, useGetIgnoredNudges } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Select, toast } from "@/shared/ui";

/** The nudges that were ignored, with who, when and why, at the end of Review & send and closed until opened. A rep sees their own; an admin everyone's, with each person's count. */
export function IgnoredNudges() {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState("");
  const query = useGetIgnoredNudges(person ? { person } : undefined);
  const page = query.data;
  if (!page || (!page.items.length && !person)) return null;
  const restore = async (kind: string, id: string) => {
    try {
      await restoreIgnoredNudge(kind as "draft" | "document", id);
      toast.success("Put back. It's waiting again.");
      void queryClient.invalidateQueries({ queryKey: getGetIgnoredNudgesQueryKey() });
      void queryClient.invalidateQueries({ queryKey: getGetDealCycleReviewQueryKey() });
      void queryClient.invalidateQueries({ queryKey: getGetDealCycleCountQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    }
  };
  return (
    <details className="rounded-lg border border-line p-3 text-sm" data-tour="ignored-nudges">
      <summary className="cursor-pointer font-medium text-fg">Ignored nudges ({page.items.length})</summary>
      {page.top_reasons ? <p className="mt-2 text-xs text-fg-muted">Reasons used in the last 30 days: {page.top_reasons}</p> : null}
      {page.signals.length ? (
        <ul className="mt-2 flex flex-col gap-0.5 text-xs text-fg-muted" aria-label="Ignores by person">
          {page.signals.map((signal) => (
            <li key={signal.person_id}>
              {signal.person}: {signal.last_30} ignored of {signal.made_30} in 30 days ({signal.last_7} in the last 7){signal.reasons ? `. ${signal.reasons}` : ""}
            </li>
          ))}
        </ul>
      ) : null}
      {page.people.length ? (
        <div className="mt-2 max-w-xs">
          <Select aria-label="Show ignored by" value={person} onChange={(event) => setPerson(event.target.value)}>
            <option value="">Everyone</option>
            {page.people.map((one) => (
              <option key={String(one.id)} value={String(one.id)}>
                {String(one.name)}
              </option>
            ))}
          </Select>
        </div>
      ) : null}
      <ul className="mt-3 flex flex-col divide-y divide-line-subtle">
        {page.items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
            <span className="min-w-0 flex-1 basis-64 break-words">
              <Link to={`/deals/${item.deal_id}`} className="font-medium text-fg hover:underline">
                {item.deal}
              </Link>
              <span className="text-fg-muted"> · {item.title}</span>
              <span className="block text-xs text-fg-muted">
                {item.who ?? "Someone"} ignored it on {formatDateTime(item.at)}: {item.reason}
                {item.vague ? <span className="ml-1.5 rounded bg-tag-amber-bg px-1.5 py-0.5 text-tag-amber-fg">Very short reason</span> : null}
              </span>
            </span>
            {item.can_restore ? (
              <Button size="sm" variant="ghost" onClick={() => void restore(item.kind, item.id)}>
                Restore
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
    </details>
  );
}
