import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { addAccount } from "@/shared/api/legacyAccounts";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

const ASSIGNABLE = new Set(["admin", "ae", "sdr", "agency"]);
const FIVE_MINUTES = 5 * 60_000;

interface Props {
  onClose: () => void;
  team: TeamMember[] | undefined;
  /** Marketing Inbound accounts need the channel they came through. */
  origin?: "marketing";
  initialName?: string;
}

/** One account by name (and website), with its owners; Beacon researches it like an imported row. */
export function AddAccountDialog({ onClose, team, origin, initialName = "" }: Props) {
  const navigate = useNavigate();
  const refresh = useRefreshAccounts();
  const marketing = origin === "marketing";
  const { data: dealOptions } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES, enabled: marketing } });
  const [name, setName] = useState(initialName);
  const [domain, setDomain] = useState("");
  const [ae, setAe] = useState("");
  const [sdr, setSdr] = useState("");
  const [channel, setChannel] = useState("");
  const [detail, setDetail] = useState("");
  const people = (team ?? []).filter((member) => ASSIGNABLE.has(member.role));
  const needsDetail = channel === "events" || channel === "other";
  const channelValue = needsDetail ? `${channel}:${detail.trim()}` : channel;
  const ready = name.trim().length > 1 && (!marketing || (channel && (!needsDetail || detail.trim())));

  const add = useMutation({
    mutationFn: () =>
      addAccount({ name: name.trim(), domain: domain.trim() || null, assigned_to_id: ae || null, sdr_id: sdr || null, marketing_channel: marketing ? channelValue : null }, origin),
    onSuccess: (batch) => {
      refresh();
      toast.success(`${batch.meta?.company_name ?? name.trim()} added`, { description: "Research runs in the background; the brief and ICP score fill in shortly." });
      onClose();
      if (batch.meta?.company_id) navigate(`/accounts/${batch.meta.company_id}`);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add the account"),
  });

  const pickPerson = (label: string, value: string, onChange: (id: string) => void) => (
    <Field label={label}>
      <Select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Unassigned</option>
        {people.map((member) => (
          <option key={member.id} value={member.id}>
            {member.name}
          </option>
        ))}
      </Select>
    </Field>
  );

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={marketing ? "Add a Marketing Inbound account" : "Add an account"}
      description="If it's already in the CRM, the existing account is used. New accounts are researched with Apollo, Hunter and Claude, which uses a few credits."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={add.isPending} disabled={!ready} onClick={() => add.mutate()}>
            Add account
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) add.mutate();
        }}
      >
        <Field label="Company name">
          <Input autoFocus value={name} onChange={(event) => setName(event.target.value)} placeholder="Acme Corp" />
        </Field>
        <Field label="Website" hint="Its domain finds the right company and matches prospects' emails to it.">
          <Input value={domain} onChange={(event) => setDomain(event.target.value)} placeholder="acme.com" inputMode="url" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          {pickPerson("AE", ae, setAe)}
          {pickPerson("SDR", sdr, setSdr)}
        </div>
        {marketing ? (
          <>
            <Field label="Channel" hint="Where the lead came from.">
              <Select value={channel} onChange={(event) => (setChannel(event.target.value), setDetail(""))}>
                <option value="">Pick the channel</option>
                {dealOptions?.marketing_sources.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            {channel === "events" ? (
              <Field label="Event">
                <Select value={detail} onChange={(event) => setDetail(event.target.value)}>
                  <option value="">Pick the event</option>
                  {dealOptions?.events.map((event) => (
                    <option key={event} value={event}>
                      {event}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : channel === "other" ? (
              <Field label="Describe the channel">
                <Input value={detail} onChange={(event) => setDetail(event.target.value)} placeholder="Partner referral" />
              </Field>
            ) : null}
          </>
        ) : null}
      </form>
    </Dialog>
  );
}
