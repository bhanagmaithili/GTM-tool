import { useQueryClient } from "@tanstack/react-query";
import { PhoneCall } from "lucide-react";
import { useState } from "react";

import { getEnrichmentSettings, getGetEnrichmentSettingsQueryKey, putEnrichmentSettings, useGetEnrichmentSettings, useGetProviderSpend } from "@/shared/api/generated/enrichment/enrichment";
import { isApiError } from "@/shared/api/http";
import { formatNumber, formatStoredTime } from "@/shared/lib/format";
import { Field, Input, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const FIELDS: { key: "phone" | "email" | "linkedin_url"; label: string }[] = [
  { key: "phone", label: "Phone" },
  { key: "email", label: "Email" },
  { key: "linkedin_url", label: "LinkedIn" },
];
const ORDERS: { value: string; label: string }[] = [
  { value: "moltsets,apollo", label: "MoltSets first, then Apollo" },
  { value: "apollo", label: "Apollo only" },
];

/** Which provider fills each contact field, what each has spent, and who hears when one fails (admins). MoltSets is the Studio agents. */
export function ProviderSpendCard() {
  const queryClient = useQueryClient();
  // A page left open must not show, or save, what was true when it loaded: someone else may have turned the Apollo fill on since.
  const settings = useGetEnrichmentSettings({ query: { staleTime: 0, refetchInterval: 30_000, refetchOnWindowFocus: true } });
  const spend = useGetProviderSpend({ days: 30 });
  const [edits, setEdits] = useState<{ phone_token_floor?: string; records_per_hour?: string; alert_emails?: string; tokens_stale_hours?: string; phone_tokens_now?: string; apollo_fill_on?: boolean; apollo_daily_alert?: string; order?: Record<string, string> }>({});
  const [busy, setBusy] = useState(false);
  if (settings.isLoading) return <Skeleton className="h-48" />;
  const view = settings.data;
  if (!view) return null;
  const orderOf = (key: (typeof FIELDS)[number]["key"]) => edits.order?.[key] ?? view.order[key].join(",");
  const emails = edits.alert_emails ?? view.alert_emails.join(", ");
  const dirty = Object.keys(edits).length > 0;
  const save = async () => {
    setBusy(true);
    try {
      const next = await putEnrichmentSettings({
        order: { phone: orderOf("phone").split(","), email: orderOf("email").split(","), linkedin_url: orderOf("linkedin_url").split(",") },
        phone_token_floor: Number(edits.phone_token_floor ?? view.phone_token_floor),
        records_per_hour: Number(edits.records_per_hour ?? view.records_per_hour),
        alert_emails: emails.split(/[,\s]+/).filter(Boolean),
        // Only when this person moved the switch: left out, the server keeps whatever it is now, so saving the alert emails can't flip it back.
        apollo_fill_on: edits.apollo_fill_on,
        apollo_daily_alert: edits.apollo_daily_alert === undefined || edits.apollo_daily_alert === "" ? undefined : Number(edits.apollo_daily_alert),
        tokens_stale_hours: Number(edits.tokens_stale_hours ?? view.tokens_stale_hours),
        phone_tokens_now: edits.phone_tokens_now === undefined || edits.phone_tokens_now === "" ? null : Number(edits.phone_tokens_now),
      });
      queryClient.setQueryData(getGetEnrichmentSettingsQueryKey(), next);
      setEdits({});
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
      await queryClient.fetchQuery({ queryKey: getGetEnrichmentSettingsQueryKey(), queryFn: () => getEnrichmentSettings() });
    } finally {
      setBusy(false);
    }
  };
  const when = view.phone_tokens_at ? formatStoredTime(view.phone_tokens_at) : null;
  const tokensNote = !when
    ? "No count reported yet"
    : view.phone_tokens_stale
      ? `Last count ${formatNumber(view.phone_tokens_last)}, from ${when}: older than ${view.tokens_stale_hours} hours, so phone is asked of MoltSets`
      : view.phone_tokens_source === "admin"
        ? `Set by ${view.phone_tokens_set_by ?? "an admin"} on ${when}, until Studio reports again`
        : `Reported by Studio on ${when}`;
  const fillOn = edits.apollo_fill_on ?? view.apollo_fill_on;
  const totals = Object.entries(spend.data?.totals ?? {});
  return (
    <SettingsCard
      tour="provider-spend"
      title="Contact data providers"
      icon={<PhoneCall aria-hidden className="size-4 text-fg-muted" />}
      description="MoltSets (the Studio agents) is asked first. When it has no data, errors, or can't serve a field, Apollo fills what is still blank, and the people named below are told. Apollo has no limit; what it spends is shown here."
      save={{ dirty, saving: busy, onSave: () => void save(), onDiscard: () => setEdits({}) }}
    >
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-4 py-3 text-sm md:grid-cols-4">
        {FIELDS.map((item) => (
          <div key={item.key}>
            <dt className="text-xs text-fg-muted">{item.label} from MoltSets</dt>
            <dd className="text-fg">{view.serving[item.key] ? "Asked first" : "Off right now: Apollo fills it"}</dd>
          </div>
        ))}
        <div>
          <dt className="text-xs text-fg-muted">Phone tokens left</dt>
          <dd className="text-fg tabular-nums">{view.phone_tokens_left === null || view.phone_tokens_left === undefined ? "Unknown" : formatNumber(view.phone_tokens_left)}</dd>
          <dd className="text-xs text-fg-muted" data-testid="tokens-source">
            {tokensNote}
          </dd>
        </div>
      </dl>
      <div className="flex items-center justify-between gap-4 border-t border-line-subtle px-4 py-3">
        <div className="min-w-0 text-sm">
          <p className="text-fg">
            Apollo fills what finished Studio runs leave blank:{" "}
            <strong data-testid="apollo-fill-state" className={fillOn ? "text-success" : "text-fg-muted"}>
              {fillOn ? "ON" : "OFF"}
            </strong>
            {edits.apollo_fill_on !== undefined ? " (not saved yet)" : ""}
          </p>
          <p className="text-xs text-fg-muted">When it is on, Apollo fills what a finished Studio run left blank. Turn it off and nothing is sent to Apollo after a run, and anything waiting is dropped. A rep's own Re-enrich click still asks Apollo.</p>
        </div>
        <Switch label="Apollo fills after Studio runs" checked={fillOn} onChange={(on) => setEdits((current) => ({ ...current, apollo_fill_on: on }))} />
      </div>
      <div className="grid grid-cols-1 gap-3 border-t border-line-subtle px-4 py-3 md:grid-cols-3">
        {FIELDS.map((item) => (
          <Field key={item.key} label={`${item.label} order`}>
            <Select aria-label={`${item.label} order`} value={orderOf(item.key)} onChange={(event) => setEdits((current) => ({ ...current, order: { ...current.order, [item.key]: event.target.value } }))}>
              {ORDERS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
        ))}
        <Field label="Don't ask MoltSets for a phone at or below this many tokens">
          <Input type="number" inputMode="numeric" min={0} value={edits.phone_token_floor ?? String(view.phone_token_floor)} onChange={(event) => setEdits((current) => ({ ...current, phone_token_floor: event.target.value }))} />
        </Field>
        <Field label={`MoltSets records an hour for email and LinkedIn (${formatNumber(view.records_last_hour)} used in the last hour)`}>
          <Input type="number" inputMode="numeric" min={1} value={edits.records_per_hour ?? String(view.records_per_hour)} onChange={(event) => setEdits((current) => ({ ...current, records_per_hour: event.target.value }))} />
        </Field>
        <Field label={`Apollo daily alert level, in credits (${formatNumber(view.apollo_credits_24h)} used in the last 24 hours)`} hint="Emails Rakesh and John once a day when the last 24 h of Apollo credits pass this number; never blocks.">
          <Input type="number" inputMode="numeric" min={1} aria-label="Apollo daily alert level" value={edits.apollo_daily_alert ?? String(view.apollo_daily_alert)} onChange={(event) => setEdits((current) => ({ ...current, apollo_daily_alert: event.target.value }))} />
        </Field>
        <Field label="Phone tokens MoltSets shows now (stands until Studio reports a newer count)">
          <Input type="number" inputMode="numeric" min={0} placeholder="Leave blank to keep the current count" value={edits.phone_tokens_now ?? ""} onChange={(event) => setEdits((current) => ({ ...current, phone_tokens_now: event.target.value }))} />
        </Field>
        <Field label="Treat a Studio count older than this many hours as unknown">
          <Input type="number" inputMode="numeric" min={1} value={edits.tokens_stale_hours ?? String(view.tokens_stale_hours)} onChange={(event) => setEdits((current) => ({ ...current, tokens_stale_hours: event.target.value }))} />
        </Field>
        <Field label="Also tell, when a provider fails (emails, comma separated)">
          <Input value={emails} onChange={(event) => setEdits((current) => ({ ...current, alert_emails: event.target.value }))} />
        </Field>
      </div>
      <div className="border-t border-line-subtle px-4 py-3">
        <p className="mb-2 text-xs text-fg-muted">Last 30 days. Credits are the provider's own; Apollo's are an estimate (1 an email, 5 a phone).</p>
        {spend.isLoading ? (
          <Skeleton className="h-16" />
        ) : (spend.data?.rows.length ?? 0) === 0 ? (
          <p className="text-sm text-fg-muted">No provider calls yet.</p>
        ) : (
          <>
            <p className="mb-2 text-sm text-fg">{totals.map(([provider, credits]) => `${provider}: ${formatNumber(credits)} credits`).join(" · ")}</p>
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-fg-muted">
                <tr>
                  {["Day", "Provider", "Field", "Calls", "Found", "None", "Errors", "Credits"].map((label) => (
                    <th key={label} className="py-1 pr-3 font-medium">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(spend.data?.rows ?? []).slice(0, 30).map((row) => (
                  <tr key={`${row.day}-${row.provider}-${row.field}`} className="border-t border-line-subtle">
                    <td className="py-1 pr-3">{row.day}</td>
                    <td className="py-1 pr-3">{row.provider}</td>
                    <td className="py-1 pr-3">{row.field}</td>
                    <td className="py-1 pr-3 tabular-nums">{formatNumber(row.calls)}</td>
                    <td className="py-1 pr-3 tabular-nums">{formatNumber(row.found)}</td>
                    <td className="py-1 pr-3 tabular-nums">{formatNumber(row.none)}</td>
                    <td className="py-1 pr-3 tabular-nums">{formatNumber(row.errors)}</td>
                    <td className="py-1 pr-3 tabular-nums">{formatNumber(row.credits)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </SettingsCard>
  );
}
