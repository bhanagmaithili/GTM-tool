import { useQueryClient } from "@tanstack/react-query";

import { Row } from "@/features/deals/DealFields";
import type { DealCreditFounderRole, DealDetail } from "@/shared/api/generated/model";
import { getGetDealQueryKey } from "@/shared/api/generated/deals/deals";
import { setDealCredit } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { money } from "@/shared/lib/money";
import { useMe } from "@/shared/session/me";
import { InlineEdit, toast } from "@/shared/ui";

const FOUNDER = [
  { value: "sourced", label: "CEO sourced it (AE keeps the credit)" },
  { value: "closed", label: "CEO closed it (no quota credit)" },
];

/** How the deal counts toward its AE's quota: first-year ACV when it isn't the value, and the CEO's part (set by the Head of Sales). */
export function DealCreditRows({ deal, canEdit }: { deal: DealDetail; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const manager = Boolean(me && !me.impersonated_by && (me.is_admin || me.capabilities.includes("manage_team")));
  // The AE sets their own deal's first-year ACV while it's open; once won, the Head of Sales does.
  const owner = Boolean(me && !me.impersonated_by && deal.owner?.id === me.id && deal.stage !== "closed_won");
  const save = async (change: { first_year_acv?: number | null; founder_role?: DealCreditFounderRole }) => {
    try {
      await setDealCredit(deal.id, { first_year_acv: deal.first_year_acv ?? null, founder_role: deal.founder_role ?? null, ...change });
      await queryClient.invalidateQueries({ queryKey: getGetDealQueryKey(deal.id) });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that change");
      throw error;
    }
  };
  return (
    <>
      <Row label="First-year ACV">
        <InlineEdit
          kind="number"
          label="First-year ACV"
          emptyLabel="Same as the value"
          value={deal.first_year_acv ?? null}
          display={deal.first_year_acv !== null && deal.first_year_acv !== undefined ? money(deal.first_year_acv, deal.currency) : undefined}
          readOnly={!canEdit || !(manager || owner)}
          onSave={(next) => save({ first_year_acv: next === null ? null : Number(next) })}
        />
      </Row>
      <Row label="CEO's part">
        <InlineEdit
          kind="select"
          label="CEO's part"
          emptyLabel="None"
          value={deal.founder_role ?? null}
          options={FOUNDER}
          display={FOUNDER.find((f) => f.value === deal.founder_role)?.label}
          readOnly={!manager}
          onSave={(next) => save({ founder_role: (next as DealCreditFounderRole) ?? null })}
        />
      </Row>
    </>
  );
}
