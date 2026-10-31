import { CheckCircle2, CircleDashed, ClipboardCheck, Linkedin } from "lucide-react";
import { useState } from "react";

import { saveMigrationLinkedin } from "@/shared/api/generated/migration/migration";
import type { MigrationOverview } from "@/shared/api/generated/model";
import { Badge, Button, Field, Input } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Each rep's HeyReach sender (spec 31.12). The key goes in once and never comes back, and it's only used to read. */
export function MigrationLinkedIn({ view, busy, onAct }: { view: MigrationOverview; busy: boolean; onAct: (work: () => Promise<MigrationOverview>) => void }) {
  const [key, setKey] = useState("");
  const [senders, setSenders] = useState<Record<string, string>>({});
  const changed = key.trim().length > 0 || Object.keys(senders).length > 0;
  const valid = Object.values(senders).every((value) => /^\d*$/.test(value.trim()));
  const save = () => {
    onAct(() => saveMigrationLinkedin({ ...(key.trim() ? { api_key: key.trim() } : {}), senders }));
    setKey("");
    setSenders({});
  };
  return (
    <SettingsCard
      title="LinkedIn senders"
      icon={<Linkedin aria-hidden className="size-4 text-fg-muted" />}
      status={view.heyreach_key_set ? <Badge tone="success">Key set</Badge> : <Badge tone="warning">No key</Badge>}
      description="Only read from: nothing goes out through HeyReach before go-live. A rep with no sender does their LinkedIn steps by hand."
    >
      <div className="flex flex-col gap-3 px-4 py-3">
        <Field label={view.heyreach_key_set ? "Replace the HeyReach API key" : "HeyReach API key"}>
          <Input type="password" autoComplete="off" value={key} onChange={(event) => setKey(event.target.value)} />
        </Field>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {view.reps.map((rep) => (
            <Field key={rep.id} label={`${rep.name}'s sender ID`}>
              <Input inputMode="numeric" value={senders[rep.id] ?? rep.heyreach_sender_id ?? ""} onChange={(event) => setSenders((current) => ({ ...current, [rep.id]: event.target.value }))} />
            </Field>
          ))}
        </div>
        <span className="flex justify-end">
          <Button disabled={busy || !changed || !valid} onClick={save}>
            Save
          </Button>
        </span>
      </div>
    </SettingsCard>
  );
}

/** Spec 31.14, read from the data. */
export function DoneMeans({ view }: { view: MigrationOverview }) {
  const passing = view.done_means.filter((check) => check.ok).length;
  return (
    <SettingsCard title="Done means" icon={<ClipboardCheck aria-hidden className="size-4 text-fg-muted" />} description={`${passing} of ${view.done_means.length} are true right now.`}>
      <ul className="divide-y divide-line-subtle">
        {view.done_means.map((check) => (
          <li key={check.key} className="flex gap-2 px-4 py-2 text-sm">
            {check.ok ? <CheckCircle2 aria-label="True" className="mt-0.5 size-4 shrink-0 text-success" /> : <CircleDashed aria-label="Not yet" className="mt-0.5 size-4 shrink-0 text-fg-muted" />}
            <span className="min-w-0">
              <span className="block break-words text-fg">{check.label}</span>
              <span className="block break-words text-xs text-fg-muted">{check.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
