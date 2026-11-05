import { History, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { AccountPicker } from "@/features/accounts/AccountPicker";
import { getGetRepTimelineQueryKey, getRepTimeline, useListReps } from "@/shared/api/generated/timeline/timeline";
import { useDebounced } from "@/shared/lib/useDebounced";
import { useMe } from "@/shared/session/me";
import { Button, Field, IconMark, Input, Page, PageHeader, SearchInput, Segmented, Select, Skeleton, Toolbar } from "@/shared/ui";

import { Timeline, type TimelineKind } from "./Timeline";
import { DEFAULT_RANGE, rangeParams, RANGES, type Range } from "./repHistoryRange";

/** A rep's own history of what they did, by kind, account, words and day. Admins open anyone's; mail and meetings follow the privacy rule. */
export function RepHistoryPage() {
  const me = useMe();
  const [params, setParams] = useSearchParams();
  const isAdmin = Boolean(me.data?.is_admin);
  const reps = useListReps({ query: { enabled: isAdmin } });
  const rep = (isAdmin && params.get("rep")) || me.data?.id;
  const range = RANGES.find((option) => option.value === params.get("range"))?.value ?? DEFAULT_RANGE;
  const days = rangeParams(range, params.get("from"), params.get("to"));
  const kinds = params.getAll("kind") as TimelineKind[];
  const accountId = params.get("account");
  const account = accountId ? { id: accountId, name: params.get("account_name") || "This account" } : null;
  const [typed, setTyped] = useState(params.get("q") ?? "");
  const words = useDebounced(typed.trim(), 300);
  // A single letter matches nearly everything, so a search starts at two.
  const searched = words.length >= 2 ? words : "";

  const update = (changes: Record<string, string | string[] | null>) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          next.delete(key);
          for (const item of value === null ? [] : Array.isArray(value) ? value : [value]) if (item) next.append(key, item);
        }
        return next;
      },
      { replace: true },
    );
  };
  // The address follows what's typed, once typing pauses.
  useEffect(() => {
    setParams(
      (current) => {
        if ((current.get("q") ?? "") === words) return current;
        const next = new URLSearchParams(current);
        if (words) next.set("q", words);
        else next.delete("q");
        return next;
      },
      { replace: true },
    );
  }, [words, setParams]);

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
      <Toolbar data-tour="rep-history-filters" className="flex-wrap items-end gap-3">
        {isAdmin ? (
          <Field label="Rep" className="w-52">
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
        <Field label="Search" className="w-64">
          <SearchInput data-tour="rep-history-search" value={typed} onChange={setTyped} placeholder="A person, account, subject or words" aria-label="Search history" />
        </Field>
        <Field label="Account" className="w-56">
          <div className="flex items-center gap-1">
            <AccountPicker value={account} onChange={(picked) => update({ account: picked.id, account_name: picked.name })} />
            {account ? (
              <Button size="sm" variant="ghost" aria-label="All accounts" onClick={() => update({ account: null, account_name: null })}>
                <X aria-hidden className="size-3.5" />
              </Button>
            ) : null}
          </div>
        </Field>
        <Segmented label="Dates" options={RANGES} value={range} onChange={(next: Range) => update({ range: next === DEFAULT_RANGE ? null : next, from: null, to: null })} />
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
            queryKey={[...getGetRepTimelineQueryKey(rep), days, accountId, searched]}
            fetchPage={(cursor, picked, signal) =>
              getRepTimeline(
                rep,
                { cursor, kind: picked.length ? picked : undefined, ...days, q: searched || undefined, account_id: accountId ?? undefined },
                { signal },
              )
            }
            initialKinds={kinds}
            onKindsChange={(picked) => update({ kind: picked })}
            linkRecords
            empty={
              searched || account
                ? { title: "Nothing matches", description: "Try other words, another account, or All time to look back through everything." }
                : { title: "Nothing in these dates", description: "Emails, calls, LinkedIn touches, meetings, notes and stage moves show up here as they happen. Try a longer time." }
            }
          />
        ) : (
          <Skeleton className="h-64" />
        )}
      </div>
    </Page>
  );
}

export default RepHistoryPage;
