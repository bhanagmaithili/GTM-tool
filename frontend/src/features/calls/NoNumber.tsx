import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PhoneOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { enrichProspects, phoneLookups } from "@/shared/api/generated/prospecting/prospecting";
import { getProspect, updateProspect } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { useCanLookUp } from "@/shared/session/canLookUp";
import { Button, Input, Tooltip, toast } from "@/shared/ui";

export interface NoNumberPerson {
  id: string;
  name: string;
}

const BATCH = 100; // The most one lookup request takes.
const WORDS: Record<string, string> = { looking: "looking it up", not_found: "number not found", failed: "lookup didn't run" };

/** On a call step with no number: an admin looks this one person up, one credit, only on the click. A rep is told an admin can. */
export function ReEnrichOne({ prospectId, variant }: { prospectId: string; variant?: "primary" | "secondary" }) {
  const queryClient = useQueryClient();
  const canLookUp = useCanLookUp();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      const { queued } = await enrichProspects({ prospect_ids: [prospectId] });
      toast.success(queued ? "Looking up their number" : "Already looking it up", { description: "One credit. If a number's found, they're back in the call queue." });
      await queryClient.invalidateQueries({ queryKey: ["phone-lookups"] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The lookup didn't start");
    } finally {
      setBusy(false);
    }
  };
  if (!canLookUp) {
    return (
      <span className="flex flex-col text-xs text-fg-muted">
        <span className="text-fg">No number on file</span>
        <span>An admin can look it up.</span>
      </span>
    );
  }
  return (
    <Tooltip content="No phone number on file. Re-enrich looks one up: one credit.">
      <Button size="sm" variant={variant} disabled={busy} onClick={() => void go()}>
        <PhoneOff /> Re-enrich
      </Button>
    </Tooltip>
  );
}

/** Add a number by hand for someone the lookup couldn't find one for. */
export function AddNumber({ prospectId, onSaved }: { prospectId: string; onSaved: () => void }) {
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const { version } = await getProspect(prospectId);
      await updateProspect(prospectId, { version, phone: phone.trim() });
      toast.success("Number saved", { description: "They're back in the call queue." });
      onSaved();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The number didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="flex items-center gap-1.5"
      onSubmit={(event) => {
        event.preventDefault();
        if (phone.trim()) void save();
      }}
    >
      <Input aria-label="Phone number" placeholder="+1 512 555 0100" value={phone} onChange={(event) => setPhone(event.target.value)} className="h-7 w-40" />
      <Button type="submit" size="sm" disabled={busy || !phone.trim()}>
        Add number
      </Button>
    </form>
  );
}

/**
 * Calls with no number (4 Nov 2026): the call queue skips them and says so, with Re-enrich for admins (15 Nov). A lookup is a provider
 * credit each, and runs only on this click. A number found puts them back in the queue; none found, and they're in the Phone number
 * not found queue for admins and the Head of Sales, while the rep can still add one by hand here.
 */
export function NoNumber({ people, onFound }: { people: NoNumberPerson[]; onFound: () => void }) {
  const queryClient = useQueryClient();
  const canLookUp = useCanLookUp();
  const ids = people.map((person) => person.id);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const key = ["phone-lookups", ids.join(",")];
  const lookups = useQuery({
    queryKey: key,
    queryFn: () => phoneLookups({ prospect_ids: ids.slice(0, 500) }),
    enabled: ids.length > 0,
    // While a lookup is under way, check back until it's done.
    refetchInterval: (query) => (query.state.data?.some((row) => row.state === "looking") ? 5_000 : false),
  });
  const states = new Map((lookups.data ?? []).map((row) => [row.prospect_id, row.state]));
  const left = useRef<number | null>(null);
  useEffect(() => {
    // Someone dropped out of the list: a number came back, so the queue takes them again.
    if (lookups.data && left.current !== null && lookups.data.length < left.current) onFound();
    if (lookups.data) left.current = lookups.data.length;
  }, [lookups.data, onFound]);
  // Until it's known who was looked up, nothing's offered, so a click can't pay for a lookup already under way.
  if (!people.length || !lookups.data) return null;
  const waiting = people.filter((person) => states.has(person.id));
  const askable = waiting.filter((person) => ["never", "failed"].includes(states.get(person.id) ?? "never")).map((person) => person.id);
  const looking = waiting.filter((person) => states.get(person.id) === "looking").length;
  const notFound = waiting.filter((person) => states.get(person.id) === "not_found").length;
  if (!waiting.length) return null;

  const reEnrich = async () => {
    setBusy(true);
    try {
      let queued = 0;
      for (let at = 0; at < askable.length; at += BATCH) queued += (await enrichProspects({ prospect_ids: askable.slice(at, at + BATCH) })).queued;
      toast.success(`Looking up ${queued} ${queued === 1 ? "number" : "numbers"}`, { description: "One credit each. Anyone found goes back in the call queue." });
      await queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The lookup didn't start");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div role="status" aria-label="Skipped: no phone number" data-tour="calls-no-number" className="flex flex-col gap-2 rounded-md border border-line px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <PhoneOff aria-hidden className="size-4 shrink-0 text-fg-muted" />
        <span className="text-fg">
          {waiting.length} skipped: no phone number
          {looking ? <span className="text-fg-muted"> · {looking} looking it up</span> : null}
          {notFound ? <span className="text-fg-muted"> · {notFound} not found</span> : null}
        </span>
        {askable.length && canLookUp ? (
          <Button size="sm" disabled={busy} onClick={() => void reEnrich()}>
            Re-enrich {askable.length} ({askable.length} {askable.length === 1 ? "credit" : "credits"})
          </Button>
        ) : null}
        {askable.length && !canLookUp ? <span className="text-fg-muted">An admin can look them up.</span> : null}
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide who" : "Who"}
        </Button>
      </div>
      {open ? (
        <ul className="flex flex-col gap-1.5">
          {waiting.map((person) => (
            <li key={person.id} className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0">
                <Link to={`/prospects/${person.id}`} className="text-fg hover:underline">
                  {person.name}
                </Link>
                {states.get(person.id) && states.get(person.id) !== "never" ? <span className="text-xs text-fg-muted"> · {WORDS[states.get(person.id)!]}</span> : null}
              </span>
              <AddNumber prospectId={person.id} onSaved={onFound} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
