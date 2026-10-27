import { useQueryClient } from "@tanstack/react-query";
import { Rocket, Sparkles } from "lucide-react";
import { useRef, useState } from "react";

import { getGetAccountAiOutreachQueryKey, useGetAccountAiOutreach } from "@/shared/api/generated/accounts/accounts";
import type { DraftCandidate } from "@/shared/api/generated/model";
import { useGetProspectOptions } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { generateAiSequence } from "@/shared/api/legacyOutreach";
import { eachLimited } from "@/shared/lib/eachLimited";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Skeleton, Tag } from "@/shared/ui";
import { labelFor } from "./labels";

// Each draft is one Claude call that takes several seconds; two at a time keeps it moving without a burst.
const PARALLEL = 2;
// Small accounts start with everyone picked; bigger ones start empty, so nobody drafts 80 emails by accident.
const PRESELECT_UP_TO = 10;
const MAX_RUN = 50;

interface Run {
  total: number;
  done: number;
  failed: number;
  reasons: string[];
  finished: boolean;
}

const plural = (count: number, word: string) => `${formatNumber(count)} ${word}${count === 1 ? "" : "s"}`;
const people = (count: number) => `${formatNumber(count)} ${count === 1 ? "person" : "people"}`;

function startingPick(people: DraftCandidate[]): Set<string> {
  const reachable = people.filter((person) => person.has_email);
  return new Set(reachable.length <= PRESELECT_UP_TO ? reachable.map((person) => person.id) : []);
}

/** Have AI draft an email sequence for the people here who don't have one, then launch them as one campaign. */
export function DraftAiEmailsDialog({ account, onClose, onLaunch }: { account: { id: string; name: string }; onClose: () => void; onLaunch: () => void }) {
  const queryClient = useQueryClient();
  const readiness = useGetAccountAiOutreach(account.id);
  const { data: options } = useGetProspectOptions({ query: { staleTime: 5 * 60_000 } });
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const stop = useRef(false);

  const r = readiness.data;
  const candidates = r?.to_draft ?? [];
  const reachable = candidates.filter((person) => person.has_email);
  const chosen = picked ?? startingPick(candidates);
  const running = Boolean(run && !run.finished);
  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };

  const draft = async () => {
    const ids = candidates.filter((person) => chosen.has(person.id)).map((person) => person.id);
    stop.current = false;
    setRun({ total: ids.length, done: 0, failed: 0, reasons: [], finished: false });
    await eachLimited(ids, PARALLEL, async (id) => {
      if (stop.current) return;
      try {
        await generateAiSequence(id);
        setRun((current) => current && { ...current, done: current.done + 1 });
      } catch (error) {
        const reason = isApiError(error) ? error.message : "failed";
        setRun((current) => current && { ...current, failed: current.failed + 1, reasons: [...new Set([...current.reasons, reason])].slice(0, 3) });
      }
    });
    setRun((current) => current && { ...current, finished: true });
    setPicked(new Set());
    void queryClient.invalidateQueries({ queryKey: getGetAccountAiOutreachQueryKey(account.id) });
  };

  const footer = running ? (
    <Button
      onClick={() => {
        stop.current = true;
      }}
    >
      Stop after these
    </Button>
  ) : run?.finished ? (
    <>
      <Button onClick={onClose}>Close</Button>
      <Button variant="primary" disabled={!r?.ready} onClick={onLaunch}>
        <Rocket /> Launch email campaign
      </Button>
    </>
  ) : (
    <>
      <Button onClick={onClose}>Cancel</Button>
      <Button variant="primary" disabled={!chosen.size || chosen.size > MAX_RUN} onClick={() => void draft()}>
        <Sparkles /> Draft {plural(chosen.size, "sequence")}
      </Button>
    </>
  );

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !running && onClose()}
      title="Draft AI emails"
      description={`AI writes each person their own email sequence from their role, persona and the account research. One AI call per person. Review any draft on the prospect's page, then launch them together.`}
      footer={footer}
    >
      {readiness.isLoading ? (
        <Skeleton className="h-32" />
      ) : run ? (
        <div className="flex flex-col gap-2 text-sm">
          <p className="font-medium text-fg">
            {run.finished ? "Done. " : "Drafting… "}
            {formatNumber(run.done)} of {formatNumber(run.total)} drafted{run.failed ? `, ${formatNumber(run.failed)} failed` : ""}
          </p>
          <svg aria-hidden viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 w-full">
            <rect width="100" height="6" rx="3" className="fill-surface-overlay" />
            <rect width={run.total ? ((run.done + run.failed) / run.total) * 100 : 0} height="6" rx="3" className="fill-accent" />
          </svg>
          {run.reasons.length ? <p className="text-fg-muted">Why some failed: {run.reasons.join("; ")}</p> : null}
          {run.finished ? <p className="text-fg-muted">{r ? `${plural(r.ready, "drafted sequence")} ready to launch at ${account.name}.` : ""}</p> : null}
        </div>
      ) : (
        <div className="flex flex-col gap-3 text-sm">
          <p className="text-fg-muted">
            {[`${formatNumber(r?.ready ?? 0)} drafted and ready to launch`, r?.launched ? `${formatNumber(r.launched)} already sent` : "", r?.stopped ? `${formatNumber(r.stopped)} not to contact` : ""]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {candidates.length ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-fg">{people(candidates.length)} without a draft</span>
                <Button size="sm" variant="ghost" onClick={() => setPicked(new Set(reachable.slice(0, MAX_RUN).map((p) => p.id)))}>
                  {reachable.length > MAX_RUN ? `Pick the first ${MAX_RUN} with an email` : "Pick everyone with an email"}
                </Button>
                {chosen.size ? (
                  <Button size="sm" variant="ghost" onClick={() => setPicked(new Set())}>
                    Clear
                  </Button>
                ) : null}
              </div>
              <ul className="max-h-72 divide-y divide-line-subtle overflow-y-auto rounded-lg border border-line">
                {candidates.map((person) => (
                  <li key={person.id}>
                    <label className="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-raised">
                      <input type="checkbox" className="accent-accent" checked={chosen.has(person.id)} onChange={() => toggle(person.id)} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-fg">{person.name}</span>
                        {person.title ? <span className="block truncate text-xs text-fg-muted">{person.title}</span> : null}
                      </span>
                      {person.persona && person.persona !== "unknown" ? <Tag>{labelFor(options?.personas, person.persona)}</Tag> : null}
                      {person.has_email ? null : <Tag color="amber">No email</Tag>}
                    </label>
                  </li>
                ))}
              </ul>
              {chosen.size > MAX_RUN ? <p className="text-danger">Draft at most {MAX_RUN} at a time.</p> : null}
            </>
          ) : (
            <p className="text-fg">Everyone here who can be contacted already has a sequence.</p>
          )}
        </div>
      )}
    </Dialog>
  );
}
