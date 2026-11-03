import type { SalesNavOverview } from "@/shared/api/generated/model";
import { API_BASE } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Badge } from "@/shared/ui";
import { SettingRow } from "@/features/settings/ui/SettingsCard";

const PATH = "/api/v1/signals/webhook/signado";

function webhookUrl(): string {
  return `${API_BASE || window.location.origin}${PATH}`;
}

/** Signado's webhook (spec 14.4): whether it's connected, when the last call came and what it stored, or what went wrong, in words. */
export function SignadoRow({ view }: { view: SalesNavOverview }) {
  const stored = `${view.signado_stored_30d ?? 0} ${view.signado_stored_30d === 1 ? "lead" : "leads"} stored in 30 days`;
  const [badge, said] = !view.signado_connected
    ? [<Badge key="b" tone="warning">Not connected</Badge>, "Waiting for the signing secret on the server (SIGNADO_WEBHOOK_SECRET). Until it's there, every call is refused."]
    : view.signado_problem
      ? [<Badge key="b" tone="warning">Needs a look</Badge>, view.signado_problem]
      : view.signado_last_at
        ? [<Badge key="b" tone="success">Connected</Badge>, `Last delivery ${formatRelative(view.signado_last_at)} · ${stored}.`]
        : [<Badge key="b" tone="success">Connected</Badge>, "Waiting for Signado's first delivery."];
  return (
    <SettingRow
      label="Signado"
      description={
        <>
          <span className="block">{said}</span>
          <span className="mt-1 block break-all text-fg-subtle">
            In Signado: Settings → Integrations → Webhooks → Add endpoint, at {webhookUrl()}, with the same signing secret.
          </span>
        </>
      }
    >
      {badge}
    </SettingRow>
  );
}
