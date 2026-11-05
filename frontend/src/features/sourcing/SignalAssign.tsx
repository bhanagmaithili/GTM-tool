import { useState } from "react";

import type { TriageRow } from "@/shared/api/generated/model";
import { nudgeSignalOwners } from "@/shared/api/generated/watchtower/watchtower";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { canOwn } from "@/shared/lib/owners";
import { Button, Field, Popover, PopoverContent, PopoverTrigger, Select, toast } from "@/shared/ui";
import { assignSignal } from "./addAsAccount";

const FIVE_MINUTES = 5 * 60_000;

export function AssignSignal({ row, tour, onDone }: { row: TriageRow; tour?: string; onDone: () => Promise<void> }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ae, setAe] = useState(row.suggested_ae?.id ?? "");
  // An account that has an SDR keeps them unless Annie changes it; the AE is the one she's here for (Rakesh, 5 Nov).
  const [sdr, setSdr] = useState(row.sdr?.id ?? row.suggested_sdr?.id ?? "");
  const people = (team ?? []).filter(canOwn);
  const go = async () => {
    setBusy(true);
    try {
      await assignSignal(row, ae, sdr);
      const names = [people.find((person) => person.id === ae)?.name, people.find((person) => person.id === sdr)?.name].filter(Boolean).join(" and ");
      toast.success(`${row.account_name ?? row.company_name ?? "The account"} is ${names}'s now, with its signal`);
      setOpen(false);
      await onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't assign that");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant="secondary" disabled={busy} data-tour={tour}>
          Assign
        </Button>
      </PopoverTrigger>
      <PopoverContent side="top" className="flex w-64 flex-col gap-3">
        <Field label="AE">
          <Select value={ae} onChange={(event) => setAe(event.target.value)}>
            <option value="">Leave as is</option>
            {people.filter((person) => person.role !== "sdr").map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
                {person.id === row.suggested_ae?.id ? " (suggested)" : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="SDR">
          <Select value={sdr} onChange={(event) => setSdr(event.target.value)}>
            <option value="">Leave as is</option>
            {people.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
                {person.id === row.sdr?.id ? " (the account's)" : person.id === row.suggested_sdr?.id ? " (suggested)" : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Button size="sm" variant="primary" loading={busy} disabled={!ae && !sdr} onClick={() => void go()}>
          Assign
        </Button>
      </PopoverContent>
    </Popover>
  );
}

/** On a signal Annie assigned: the bell for the account's AE and SDR, once a day each. */
export function NudgeOwners({ row, tour }: { row: TriageRow; tour?: string }) {
  const [busy, setBusy] = useState(false);
  const nudge = async () => {
    setBusy(true);
    try {
      const { told } = await nudgeSignalOwners(row.id);
      toast.success(told ? `Nudged ${[row.ae?.name, row.sdr?.name].filter(Boolean).join(" and ")}` : "They were nudged about this today already");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't nudge them");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button size="sm" variant="secondary" loading={busy} onClick={() => void nudge()} data-tour={tour}>
      Nudge
    </Button>
  );
}
