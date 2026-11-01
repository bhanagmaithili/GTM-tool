import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { channelLabel } from "@/shared/lib/channels";
import { toCsv } from "@/shared/lib/csv";
import { humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";

/** The classic Pipeline export's columns, then engagement, from the same filtered deals the board shows. */
export function dealsCsv(rows: DealCard[], options: DealOptions | undefined): string {
  const stage = (id: string) => options?.stages.find((s) => s.id === id)?.label ?? humanize(id);
  const header = [
    "Deal Name", "Company", "Stage", "Value", "Currency", "Owner", "SDR", "Geography", "Health", "Health Score", "Priority", "Commit",
    "Date of Meeting", "Close Date", "Days In Stage", "Over Stage Limit", "Last Activity", "Contacts", "Tags", "Next Step", "Source",
    "Marketing Lead", "Marketing Source", "Forecast", "MEDDPICC Score", "Deal ID", "Created",
    "Engagement", "Engagement Reason", "Last Touch From Us", "Last Touch From Them",
  ];
  const lines = rows.map((d) => [
    d.name,
    d.account?.name,
    stage(d.stage),
    d.value,
    d.currency,
    d.owner?.name,
    d.sdr?.name,
    d.region || d.geography,
    labelOf(options?.healths, d.health),
    d.health_score,
    d.priority,
    d.commit ? "Yes" : "No",
    d.close_date_est,
    d.close_date,
    d.days_in_stage,
    d.stalled ? "Yes" : "No",
    d.last_activity_at?.slice(0, 10),
    d.contact_count,
    d.tags.join("; "),
    d.next_step,
    labelOf(options?.sources, d.source),
    d.is_marketing_lead ? "Yes" : "No",
    channelLabel(d.marketing_source, options?.marketing_sources),
    d.forecast_category.replace("_", " "),
    d.meddpicc_score,
    d.id,
    d.created_at.slice(0, 10),
    d.engagement?.label,
    d.engagement?.reason,
    d.engagement?.last_rep?.at.slice(0, 10),
    d.engagement?.last_client?.at.slice(0, 10),
  ]);
  return toCsv([header, ...lines]);
}
