import { History } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { getGetRepTimelineQueryKey, getRepTimeline, useListReps } from "@/shared/api/generated/timeline/timeline";
import { useMe } from "@/shared/session/me";
import { Field, IconMark, Input, Page, PageHeader, Segmented, Select, Skeleton, Toolbar } from "@/shared/ui";

import { Timeline, type TimelineKind } from "./Timeline";
import { rangeDays, RANGES, type Range } from "./repHistoryRange";

/** A rep's own history of what they did, by kind and day. An admin can open anyone's; mail and meetings follow the privacy rule. */
export function RepHistoryPage() {
  const me = useMe();
  const [params, setParams] = useSearchParams();
  const isAdmin = Boolean(me.data?.is_admin);
  const reps = useListReps({ query: { enabled: isAdmin } });
  const rep = (isAdmin && params.get("rep")) || me.data?.id;
  const range = (RANGES.find((option) => option.value === params.get("range"))?.value ?? "30d") as Range;
  const days = rangeDays(range, params.get("from"), params.get("to"));
  const kinds = params.getAll("kind") as TimelineKind[];

  const update = (changes: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      next.delete(key);
      for (const item of value === null ? [] : Array.isArray(value) ? value : [value]) if (item) next.append(key, item);
    }
    setParams(next, { replace: true });
  };

  const whose = rep === me.data?.id ? "Your" : `${reps.data?.find((option) => option.id === rep)?.name ?? "This rep"}'s`;
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <History aria-hidden className="size-4" />
          </IconMark>
        }
        title="Activity history"
        description={`${whose} emails, calls, LinkedIn, meetings, notes and stage moves, newest first.`}
      />
      <Toolbar data-tour="rep-history-filters" className="flex-wrap gap-3">
        {isAdmin ? (
          <Field label="Rep" className="w-56">
            <Select data-tour="rep-history-picker" value={rep ?? ""} onChange={(event) => update({ rep: event.target.value === me.data?.id ? null : event.target.value })}>
              {me.data ? <option value={me.data.id}>Me</option> : null}
              {(reps.data ?? [])
                .filter((option) => option.id !== me.data?.id)
                .map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.name}
                    {option.active ? "" : " (former)"}
                  </option>
                ))}
            </Select>
          </Field>
        ) : null}
        <Segmented label="Dates" options={RANGES} value={range} onChange={(next) => update({ range: next === "30d" ? null : next, from: null, to: null })} />
        {range === "custom" ? (
          <>
            <Field label="From">
              <Input type="date" value={days.from ?? ""} onChange={(event) => update({ from: event.target.value })} />
            </Field>
            <Field label="To">
              <Input type="date" value={days.to ?? ""} min={days.from ?? undefined} onChange={(event) => update({ to: event.target.value })} />
            </Field>
          </>
        ) : null}
      </Toolbar>
      <div data-tour="rep-history-feed" className="mx-auto w-full max-w-3xl px-4 py-5 md:px-6">
        {rep ? (
          <Timeline
            key={rep}
            queryKey={[...getGetRepTimelineQueryKey(rep), days.from, days.to]}
            fetchPage={(cursor, picked, signal) =>
              getRepTimeline(rep, { cursor, kind: picked.length ? picked : undefined, from: days.from ?? undefined, to: days.to ?? undefined }, { signal })
            }
            initialKinds={kinds}
            onKindsChange={(picked) => update({ kind: picked })}
            linkRecords
            empty={{ title: "Nothing in these dates", description: "Emails, calls, LinkedIn touches, meetings, notes and stage moves show up here as they happen." }}
          />
        ) : (
          <Skeleton className="h-64" />
        )}
      </div>
    </Page>
  );
}

export default RepHistoryPage;
