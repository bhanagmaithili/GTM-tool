import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getEventLogisticsReadLogisticsQueryKey, useEventLogisticsReadLogistics } from "@/shared/api/generated/event-logistics/event-logistics";
import type { Logistics } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

export const CURRENCIES = ["USD", "GBP", "INR", "EUR"] as const;

export const ITEM_STATUS = { pending: "Pending", done: "Done", not_needed: "Not needed" } as const;
export const BOOTH_STATUS = { have: "Have it", covered_by_package: "Covered by the package", to_buy: "To buy", to_ship: "To ship" } as const;

/** What an event's logistics tabs read, and a way to run a change: the screen takes the answer the server sends back. */
export function useLogistics(eventId: string) {
  const queryClient = useQueryClient();
  const query = useEventLogisticsReadLogistics(eventId);
  const [busy, setBusy] = useState(false);
  const change = async (work: () => Promise<Logistics | void>, fallback = "That didn't save") => {
    setBusy(true);
    try {
      const next = await work();
      if (next) queryClient.setQueryData(getEventLogisticsReadLogisticsQueryKey(eventId), next);
      else await queryClient.invalidateQueries({ queryKey: getEventLogisticsReadLogisticsQueryKey(eventId) });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  return { query, data: query.data, busy, change };
}

export function money(amount?: string | null, currency?: string | null, vat?: boolean | null): string {
  if (amount == null || amount === "") return "";
  const text = `${currency ?? ""} ${Number(amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}`.trim();
  return vat == null ? text : `${text} (${vat ? "VAT included" : "no VAT"})`;
}

export interface Cost {
  amount: string;
  currency: string;
  vat: "" | "yes" | "no";
}

export const emptyCost = (): Cost => ({ amount: "", currency: "USD", vat: "" });
export const costBody = (cost: Cost) => ({ amount: cost.amount.trim() || null, currency: cost.amount.trim() ? cost.currency : null, vat_included: cost.vat === "" ? null : cost.vat === "yes" });
