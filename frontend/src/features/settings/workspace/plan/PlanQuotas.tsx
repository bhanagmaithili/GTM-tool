import { useQueryClient } from "@tanstack/react-query";
import { Target } from "lucide-react";
import { useState } from "react";

import type { PlanPerson, PlanQuota, PlanQuotaInKind, PlanView } from "@/shared/api/generated/model";
import { getGetPlanQueryKey, updateQuota } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Input, Select, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const KIND: Record<PlanQuotaInKind, string> = { ae_closure: "AE closure quota (quarter)", sdr_points: "SDR points (month)" };

/** First day of the quarter or month that holds a date, as the quota table keys periods. */
function periodStart(kind: PlanQuotaInKind, day: string): string {
  const [year, month] = day.split("-").map(Number);
  const first = kind === "ae_closure" ? Math.floor((month - 1) / 3) * 3 + 1 : month;
  return `${year}-${String(first).padStart(2, "0")}-01`;
}

/**
 * Quotas as a table: an AE's closure quota for a quarter or an SDR's points for a month, for everyone in the role or one
 * person (their own row wins and covers their ramp). Each change saves on its own and is in the audit trail.
 */
export function PlanQuotas({ quotas, people, canEdit }: { quotas: PlanQuota[]; people: PlanPerson[]; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<PlanQuotaInKind>("ae_closure");
  const [day, setDay] = useState("");
  const [who, setWho] = useState("");
  const [amount, setAmount] = useState("");

  const save = async (body: { kind: PlanQuotaInKind; period_start: string; user_id?: string | null; amount: number | null }) => {
    try {
      const view: PlanView = await updateQuota(body);
      queryClient.setQueryData(getGetPlanQueryKey(), view);
      await queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/plan") });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that quota");
    }
  };
  const roleOf = kind === "ae_closure" ? "ae" : "sdr";
  const candidates = people.filter((p) => p.plan_role === roleOf);
  const rows = [...quotas].sort((a, b) => a.kind.localeCompare(b.kind) || a.period_start.localeCompare(b.period_start) || (a.person?.name ?? "").localeCompare(b.person?.name ?? ""));

  return (
    <SettingsCard
      title="Quotas by period"
      icon={<Target aria-hidden className="size-4 text-fg-muted" />}
      description="A quota for a quarter (AEs) or a month (SDRs), for everyone in the role or one person. A person's own row wins and covers their ramp; with no row, the plan's numbers above apply."
    >
      <ul className="flex flex-col divide-y divide-line-subtle px-4" data-tour="plan-quotas">
        {rows.map((q) => (
          <li key={q.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2 text-sm">
            <div className="min-w-0 flex-1 basis-48">
              <p className="text-fg">
                {KIND[q.kind]} · from {formatDay(q.period_start)}
              </p>
              <p className="text-xs text-fg-muted">
                {q.person ? q.person.name : "Everyone in the role"}
                {q.note ? ` · ${q.note}` : ""}
              </p>
            </div>
            <Input
              type="number"
              aria-label={`${KIND[q.kind]} from ${q.period_start}${q.person ? ` for ${q.person.name}` : ""}`}
              defaultValue={q.amount}
              disabled={!canEdit}
              onBlur={(e) => {
                const next = Number(e.target.value);
                if (Number.isFinite(next) && next !== q.amount) void save({ kind: q.kind, period_start: q.period_start, user_id: q.person?.id ?? null, amount: next });
              }}
              className="h-8 w-32"
            />
            <span className="w-24 text-right text-fg-muted tabular-nums">{q.kind === "ae_closure" ? money(q.amount, "USD") : `${q.amount} pts`}</span>
            {canEdit ? (
              <Button size="sm" variant="ghost" onClick={() => void save({ kind: q.kind, period_start: q.period_start, user_id: q.person?.id ?? null, amount: null })}>
                Remove
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      {canEdit ? (
        <div className="flex flex-wrap items-end gap-2 border-t border-line-subtle px-4 py-3">
          <Select aria-label="Kind of quota" value={kind} onChange={(e) => setKind(e.target.value as PlanQuotaInKind)} className="h-8 w-56">
            <option value="ae_closure">{KIND.ae_closure}</option>
            <option value="sdr_points">{KIND.sdr_points}</option>
          </Select>
          <Input type="date" aria-label="A day in the period" value={day} onChange={(e) => setDay(e.target.value)} className="h-8 w-40" />
          <Select aria-label="Who the quota is for" value={who} onChange={(e) => setWho(e.target.value)} className="h-8 w-48">
            <option value="">Everyone in the role</option>
            {candidates.map((p) => (
              <option key={p.user.id} value={p.user.id}>
                {p.user.name}
              </option>
            ))}
          </Select>
          <Input type="number" aria-label="Quota amount" placeholder={kind === "ae_closure" ? "USD" : "Points"} value={amount} onChange={(e) => setAmount(e.target.value)} className="h-8 w-28" />
          <Button
            size="sm"
            variant="primary"
            disabled={!day || amount === "" || !Number.isFinite(Number(amount))}
            onClick={() => {
              void save({ kind, period_start: periodStart(kind, day), user_id: who || null, amount: Number(amount) });
              setDay("");
              setAmount("");
            }}
          >
            Set quota
          </Button>
        </div>
      ) : null}
    </SettingsCard>
  );
}
