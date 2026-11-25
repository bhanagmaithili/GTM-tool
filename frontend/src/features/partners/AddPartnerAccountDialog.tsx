import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { getListPartnerAccountsQueryKey, useAddPartnerAccount } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerPerson } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, MultiSelect, Select, toast } from "@/shared/ui";
import { usePartnerTags } from "./usePartnerTags";

/** One partner account by hand: the company (an existing one by its website, else a new one) and its Partnerships row. The tags are Partnerships' own lists. */
export function AddPartnerAccountDialog({ onClose, team }: { onClose: () => void; team: PartnerPerson[] }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const options = usePartnerTags();
  const { data: me } = useMe();
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [ae, setAe] = useState(() => (team.some((person) => person.id === me?.id) ? (me?.id ?? "") : ""));
  const [sdr, setSdr] = useState("");
  const [types, setTypes] = useState<string[]>([]);
  const [platforms, setPlatforms] = useState<string[]>([]);
  const [tier, setTier] = useState("");
  const [motion, setMotion] = useState("");
  const [source, setSource] = useState("");
  const ready = name.trim().length > 1 && domain.trim().includes(".") && Boolean(ae);

  const add = useAddPartnerAccount({
    mutation: {
      onSuccess: (account) => {
        void queryClient.invalidateQueries({ queryKey: getListPartnerAccountsQueryKey() });
        toast.success(`${account.name} added`, { description: "It's in Partnerships now. Nothing runs on it automatically." });
        onClose();
        navigate(`/partners/accounts/${account.id}`);
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add the partner account"),
    },
  });
  const save = () =>
    add.mutate({
      data: { name: name.trim(), domain: domain.trim(), ae_id: ae, sdr_id: sdr || null, partner_types: types, platforms, tier: tier || null, motion: motion || null, source: source || null },
    });
  const pick = (label: string, value: string, onChange: (next: string) => void, choices: { value: string; label: string }[], blank: string) => (
    <Field label={label}>
      <Select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{blank}</option>
        {choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </Select>
    </Field>
  );
  const people = team.map((person) => ({ value: person.id, label: person.name }));

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Add a partner account"
      description="If the company is already in the CRM, it's used as it is and only gets a Partnerships row. A new company is saved as you enter it, with no research or lookups."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={add.isPending} disabled={!ready} onClick={save}>
            Add partner account
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) save();
        }}
      >
        <Field label="Company name">
          <Input autoFocus value={name} onChange={(event) => setName(event.target.value)} placeholder="Infosys" />
        </Field>
        <Field label="Website" hint="The company is matched by this domain.">
          <Input value={domain} onChange={(event) => setDomain(event.target.value)} placeholder="infosys.com" inputMode="url" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          {pick("Partner AE", ae, setAe, people, "Pick the owner")}
          {pick("Partner SDR", sdr, setSdr, people, "The default SDR")}
        </div>
        <div className="flex flex-wrap gap-2">
          <MultiSelect label="Partner type" options={options.partner_type} value={types} onChange={setTypes} />
          <MultiSelect label="Platforms" options={options.platforms} value={platforms} onChange={setPlatforms} />
        </div>
        <div className="grid grid-cols-3 gap-3">
          {pick("Tier", tier, setTier, options.tier, "—")}
          {pick("Motion", motion, setMotion, options.motion, "—")}
          {pick("Source", source, setSource, options.source, "—")}
        </div>
      </form>
    </Dialog>
  );
}
