import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useId, useState, type ReactNode } from "react";

import { listProspects } from "@/shared/api/generated/prospects/prospects";
import { enrollLeftOut, useCheckEnrollment, useEnrollPeople, useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { useDebounced } from "@/shared/lib/useDebounced";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, Segmented, Select, Spinner, Switch, toast } from "@/shared/ui";
import { EnrollBlockers } from "./EnrollBlockers";
import { people } from "./labels";
import { ProspectSearch, type Picked } from "./ProspectSearch";
import { useRefreshSequences } from "./useRefreshSequences";

const MAX = 500;
const PAGE = 200;

/** Everyone at the account, a page at a time (lists page at most 200). */
async function everyoneAt(accountId: string): Promise<string[]> {
  const ids: string[] = [];
  for (let offset = 0; offset < MAX; offset += PAGE) {
    const page = await listProspects({ account_id: accountId, limit: PAGE, offset });
    ids.push(...page.items.map((p) => p.id));
    if (ids.length >= page.total || !page.items.length) break;
  }
  return ids;
}

interface Props {
  /** Already chosen, e.g. from the sequence's own page. */
  sequence?: { id: string; name: string; reviewed?: boolean };
  /** Who's being added; without it (and without an account or a selection), pick people here. */
  prospectIds?: string[];
  /** A list selection that has to be read first, e.g. "all 240 matching". */
  resolve?: () => Promise<string[]>;
  /** Everyone at an account, together. */
  account?: { id: string; name: string };
  /** Shown first in the dialog, e.g. where the people came from. */
  intro?: ReactNode;
  onClose: () => void;
  onDone?: () => void;
}

/** Add people to a sequence: who can join (and why not), whose mailbox sends, when it starts, and for an account, a staggered start. */
export function EnrollDialog({ sequence, prospectIds, resolve, account, intro, onClose, onDone }: Props) {
  const refresh = useRefreshSequences();
  const instance = useId();
  const [sequenceId, setSequenceId] = useState(sequence?.id ?? "");
  const [picked, setPicked] = useState<Picked[]>([]);
  const { data: me } = useMe();
  // An admin adding someone else's people usually wants their SDR or AE to send, so replies and tasks reach them.
  const [chosen, setSendAs] = useState<"me" | "owner" | null>(null);
  const sendAs = chosen ?? (me?.is_admin ? "owner" : "me");
  const [later, setLater] = useState(false);
  const [start, setStart] = useState("");
  const [stagger, setStagger] = useState(account ? 1 : 0);
  const [together, setTogether] = useState(Boolean(account));
  const picking = !prospectIds && !resolve && !account;
  const loaded = useQuery({
    queryKey: ["enroll-people", instance],
    queryFn: () => (resolve ? resolve() : everyoneAt(account?.id ?? "")),
    enabled: !prospectIds && !picking,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  const ids = prospectIds ?? (picking ? picked.map((p) => p.id) : loaded.data);
  // Who no sequence can take (a finance title, a deleted account), listed before one is picked (5 Nov 2026).
  const leftOut = useQuery({ queryKey: ["enroll-left-out", ids?.join(",")], queryFn: () => enrollLeftOut({ prospect_ids: ids ?? [] }), enabled: Boolean(ids?.length && ids.length <= MAX), staleTime: 60_000 });
  const sequences = useListSequences(undefined, { query: { enabled: !sequence, staleTime: 60_000 } });
  const live = (sequences.data ?? []).filter((s) => s.status === "active" && s.version);
  const chosenSequence = sequence ?? live.find((s) => s.id === sequenceId);
  const name = chosenSequence?.name ?? "the sequence";

  // Everyone at an account leaves out people on its open deals; picking them by hand is the rep's call.
  const everyone = Boolean(account);
  const { mutate: runCheck, data: checks, variables, isPending: checking, error: checkError } = useCheckEnrollment();
  // Whose mailbox sends changes who can join: a teammate's recent touch blocks someone, the sender's own doesn't.
  const key = sequenceId && ids?.length && ids.length <= MAX ? `${sequenceId}|${sendAs}|${ids.join(",")}` : "";
  const settled = useDebounced(key, 300);
  useEffect(() => {
    if (!settled) return;
    const [sequenceToCheck, sender, list] = settled.split("|");
    runCheck({ sequenceId: sequenceToCheck, data: { prospect_ids: list.split(","), send_as: sender === "owner" ? "owner" : "me", everyone } });
  }, [settled, runCheck, everyone]);
  const fresh = variables && key === `${variables.sequenceId}|${variables.data.send_as}|${variables.data.prospect_ids.join(",")}` ? checks : undefined;
  const ok = fresh?.filter((row) => row.ok).length ?? 0;
  const blocked = fresh?.filter((row) => !row.ok) ?? [];
  // Nothing is overridden until an AE or admin says why, person by person or a group at once. The server checks it again.
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const letPast = blocked.filter((row) => row.can_override && overrides[row.prospect_id]);
  const adding = ok + letPast.length;

  const enroll = useEnrollPeople();
  const submit = async () => {
    if (!ids?.length) return;
    try {
      const result = await enroll.mutateAsync({
        sequenceId,
        data: { prospect_ids: ids, overrides: letPast.map((row) => ({ prospect_id: row.prospect_id, reason: overrides[row.prospect_id] })), send_as: sendAs, start_at: later && start ? new Date(start).toISOString() : null, stagger_days: ids.length > 1 ? stagger : 0, as_account: together, everyone },
      });
      const reasons = [...new Set(result.skipped.map((row) => row.reason).filter(Boolean))].slice(0, 2).join("; ");
      const waiting = result.queued ? `${people(result.queued)} waiting for room in the day.` : "";
      toast.success(`${people(result.enrolled)} added to ${name}`, { description: [waiting, result.skipped.length ? `${result.skipped.length} skipped: ${reasons}` : ""].filter(Boolean).join(" ") || undefined });
      refresh({ sequenceId, prospectId: ids.length === 1 ? ids[0] : null });
      onDone?.();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "They weren't added");
    }
  };

  const who = account ? `everyone at ${account.name}` : ids?.length ? people(ids.length) : "people";
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !enroll.isPending && onClose()}
      title={`Add ${who} to ${sequence ? sequence.name : "a sequence"}`}
      description="Each person gets the live version's first step in their next sending hours. Anyone who can't join is left out, with the reason."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={enroll.isPending} disabled={!sequenceId || !fresh || adding === 0 || checking} onClick={() => void submit()}>
            {fresh ? `Add ${people(adding)}` : "Add"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        {intro}
        {sequence ? null : (
          <Field label="Sequence" hint={sequences.data && !live.length ? "No sequence is live yet: publish one on Sequences first." : undefined}>
            <Select value={sequenceId} onChange={(event) => setSequenceId(event.target.value)}>
              <option value="">Pick a sequence…</option>
              {live.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} · {s.step_count} steps
                </option>
              ))}
            </Select>
          </Field>
        )}
        {chosenSequence && "reviewed" in chosenSequence ? <p className="text-xs text-fg-muted">{chosenSequence.reviewed ? "Its drafts wait on Review & send: nothing goes without a rep's click." : "Its steps send by themselves, without a click."}</p> : null}
        {picking ? (
          <div className="flex flex-col gap-2">
            <ProspectSearch placeholder="Find people to add" exclude={picked.map((p) => p.id)} onPick={(person) => setPicked((current) => [...current, person])} />
            {picked.length ? (
              <ul className="flex flex-wrap gap-1.5">
                {picked.map((person) => (
                  <li key={person.id} className="inline-flex h-7 items-center gap-1 rounded-md border border-line pr-1 pl-2 text-sm">
                    {person.name}
                    <button type="button" aria-label={`Remove ${person.name}`} onClick={() => setPicked((current) => current.filter((p) => p.id !== person.id))} className="grid size-5 place-items-center rounded text-fg-muted hover:bg-surface-overlay">
                      <X className="size-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-fg-muted">To add many at once, filter Prospects, select them and use Add to a sequence.</p>
            )}
          </div>
        ) : null}
        {loaded.isError ? <p className="text-danger">Couldn&apos;t read who&apos;s selected. Close this and try again.</p> : null}
        {ids && ids.length > MAX ? <p className="text-danger">Add at most {MAX} at a time; narrow the list first.</p> : null}
        {!fresh && leftOut.data?.length ? (
          <div className="flex flex-col gap-1" data-tour="enroll-left-out">
            <p className="text-fg">Left out, whichever sequence you pick:</p>
            <ul className="flex flex-col gap-0.5 text-xs text-fg-muted">
              {leftOut.data.map((row) => (
                <li key={row.prospect_id}>
                  {row.name}: {row.reason}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {checking && !fresh ? (
          <p className="flex items-center gap-2 text-fg-muted">
            <Spinner className="size-3.5" /> Checking who can join…
          </p>
        ) : checkError ? (
          <p className="text-danger">{isApiError(checkError) ? checkError.message : "Couldn't check who can join"}</p>
        ) : fresh ? (
          <div className="flex flex-col gap-1.5">
            <p className="text-fg">
              {ok ? `${people(ok)} can join.` : "No one here can join right now."}
              {letPast.length ? ` ${people(letPast.length)} more by override.` : ""}
            </p>
            {blocked.length ? (
              <EnrollBlockers
                rows={blocked}
                overrides={overrides}
                onOverride={(chosen, reason) => setOverrides((current) => ({ ...current, ...Object.fromEntries(chosen.map((id) => [id, reason])) }))}
                onUndo={(chosen) => setOverrides((current) => Object.fromEntries(Object.entries(current).filter(([id]) => !chosen.includes(id))))}
              />
            ) : null}
          </div>
        ) : null}
        <Field label="Send from" hint="Emails go from that mailbox, and their calls and LinkedIn steps land on that person's My day.">
          <Segmented label="Send from" value={sendAs} onChange={setSendAs} options={[{ value: "me", label: "My Gmail" }, { value: "owner", label: "Each person's SDR or AE" }]} className="self-start" />
        </Field>
        <Field label="Start">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented label="Start" value={later ? "later" : "now"} onChange={(value) => setLater(value === "later")} options={[{ value: "now", label: "Now" }, { value: "later", label: "Later" }]} />
            {later ? <Input type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} className="w-auto" aria-label="Start on" /> : null}
          </div>
        </Field>
        {ids && ids.length > 1 ? (
          <div className="flex flex-col gap-3 rounded-md border border-line px-3 py-2.5">
            <label className="flex flex-wrap items-center gap-2 text-fg">
              Space their starts
              <Input type="number" min={0} max={10} value={stagger} onChange={(event) => setStagger(Math.min(10, Math.max(0, Math.round(Number(event.target.value) || 0))))} className="w-16" aria-label="Business days between starts" />
              business days apart
            </label>
            <label className="flex items-center justify-between gap-3 text-fg">
              <span>
                Treat them as one account
                <span className="block text-xs text-fg-muted">When one replies, the others pause, so nobody gets a follow-up after a colleague answered.</span>
              </span>
              <Switch label="Treat them as one account" checked={together} onChange={setTogether} />
            </label>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
