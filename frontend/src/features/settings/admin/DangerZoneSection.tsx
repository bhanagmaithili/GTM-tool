import { AlertTriangle } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { wipe } from "@/shared/api/legacyAdmin";
import { humanize } from "@/shared/lib/format";
import { Button, Input, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { isOwner } from "@/shared/session/roles";

const WIPES = [
  {
    scope: "account-sourcing" as const,
    title: "Clear Account Sourcing",
    phrase: "CLEAR ACCOUNT SOURCING",
    removes: "Every account imported through Account Sourcing, with its prospects, deals, activity, meetings, signals and custom demos, and all import batches.",
  },
  {
    scope: "workspace" as const,
    title: "Clear the workspace",
    phrase: "CLEAR WORKSPACE",
    removes: "All accounts, prospects, deals, meetings, tasks, activity, signals, custom demos, battlecards and import batches. Users and settings stay.",
  },
];

function Wipe({ scope, title, phrase, removes, allowed }: (typeof WIPES)[number] & { allowed: boolean }) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const armed = typed.trim() === phrase;
  const run = async () => {
    if (!armed || busy) return;
    setBusy(true);
    try {
      const { summary } = await wipe(scope, typed.trim());
      const counts = Object.entries(summary)
        .filter(([, n]) => n)
        .map(([key, n]) => `${n} ${humanize(key).toLowerCase()}`);
      setResult(counts.length ? `Removed ${counts.join(", ")}.` : "There was nothing to remove.");
      toast.success(`${title}: done`);
      setTyped("");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : `${title} failed`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-2 px-4 py-3">
      <p className="text-sm font-medium text-fg">{title}</p>
      <p className="text-xs text-fg-muted">{`Deletes for good, with no Trash to restore from: ${removes}`}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          aria-label={`Type ${phrase} to confirm`}
          placeholder={`Type ${phrase}`}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => event.key === "Enter" && void run()}
          disabled={!allowed}
          className="h-8 w-72 font-mono text-xs"
        />
        <Button size="sm" variant="danger" disabled={!allowed || !armed || busy} onClick={() => void run()}>
          {busy ? "Deleting…" : title}
        </Button>
      </div>
      {result ? <p className="text-xs text-fg-muted">{result}</p> : null}
    </div>
  );
}

/** Team-wide, permanent wipes: superadmins only, each with its phrase typed exactly, and each one logged. */
export function DangerZoneSection({ me }: SectionProps) {
  const allowed = isOwner(me.role) && !me.impersonated_by;
  return (
    <SettingsCard
      title="Danger zone"
      icon={<AlertTriangle aria-hidden className="size-4 text-danger" />}
      description="These delete data for everyone, permanently. Use them only to start over, never to tidy up. Each one goes in the access log."
      readOnlyNote={allowed ? undefined : "Only a superadmin can wipe data."}
    >
      {WIPES.map((item) => (
        <Wipe key={item.scope} {...item} allowed={allowed} />
      ))}
    </SettingsCard>
  );
}
