import { useQueryClient } from "@tanstack/react-query";

import { getGetWorkTimezoneQueryKey, useGetWorkTimezone, useSetWorkTimezone } from "@/shared/api/generated/me/me";
import type { WorkZone as WorkZoneRead } from "@/shared/api/generated/model";
import { Select } from "@/shared/ui/form";

const UNSET = "";

/** Which time zone your nightly drafts and daily sending room follow. Dates on the screens stay on the browser's time. */
export function WorkZone() {
  const queryClient = useQueryClient();
  const key = getGetWorkTimezoneQueryKey();
  const zone = useGetWorkTimezone({ query: { staleTime: 5 * 60_000 } });
  const { mutate, isError } = useSetWorkTimezone({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData<WorkZoneRead>(key, saved),
      onError: () => void queryClient.invalidateQueries({ queryKey: key }),
    },
  });
  const data = zone.data;
  if (!data) return null;
  const chosen = data.work_timezone ?? UNSET;
  const known = new Set([...(data.friendly ?? []).map((option) => option.name), ...(data.others ?? [])]);
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted" data-tour="work-timezone">
      <label htmlFor="work-timezone">Work time zone</label>
      <Select id="work-timezone" className="w-auto" value={chosen} onChange={(event) => mutate({ data: { work_timezone: event.target.value || null } })}>
        <option value={UNSET}>Workspace default ({data.workspace_timezone})</option>
        {chosen && !known.has(chosen) ? <option value={chosen}>{chosen}</option> : null}
        {(data.friendly ?? []).map((option) => (
          <option key={option.name} value={option.name}>
            {option.label}
          </option>
        ))}
        <optgroup label="Other">
          {(data.others ?? []).map((name) => (
            <option key={name} value={name}>
              {name.replace(/_/g, " ")}
            </option>
          ))}
        </optgroup>
      </Select>
      <span className="hidden md:inline">Your nightly drafts and daily sending room follow this zone.</span>
      {isError ? (
        <span role="alert" className="text-danger">
          Couldn't save that.
        </span>
      ) : null}
    </div>
  );
}
