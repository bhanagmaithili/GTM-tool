import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getEventLogisticsReadLogisticsQueryKey, useEventLogisticsReadLogistics } from "@/shared/api/generated/event-logistics/event-logistics";
import type { Logistics } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { toast } from "@/shared/ui";

export const CURRENCIES = ["USD", "GBP", "INR", "EUR"] as const;

/** What a Not Applicable value reads as everywhere on the Logistics tab. */
export const NOT_APPLICABLE = "Not Applicable";
// The stored value `not_needed` is shown as "Not Applicable" in every dropdown of the Logistics tab.
export const ITEM_STATUS = { pending: "Pending", done: "Done", not_needed: NOT_APPLICABLE } as const;
export const BOOTH_STATUS = { have: "Have it", covered_by_package: "Covered by the package", to_buy: "To buy", to_ship: "To ship", not_needed: "Not Applicable" } as const;
export const SHIPMENT_STATUS = { planned: "Planned", booked: "Booked", in_transit: "In transit", delivered: "Delivered", returned: "Returned", not_needed: "Not Applicable" } as const;
export const PROMOTION_STATUS = { planned: "Planned", in_progress: "In progress", done: "Done", not_needed: "Not Applicable" } as const;
/** Settled, so nothing left to do on it. */
export const SHIPMENT_CLOSED = ["delivered", "returned", "not_needed"];

const ALL_LABELS: Record<string, string> = {
  ...ITEM_STATUS, ...BOOTH_STATUS,
  planned: "Planned", booked: "Booked", in_transit: "In transit", delivered: "Delivered", returned: "Returned", in_progress: "In progress",
};

/** "in_transit" becomes "In transit": the raw value, made readable. */
export function humanise(value: string): string {
  const text = value.replace(/[_-]+/g, " ").trim();
  return text ? text[0].toUpperCase() + text.slice(1) : value;
}

export interface SelectOption { value: string; label: string; disabled?: boolean }

/**
 * The options of a status dropdown. When the stored value is not one of them (an older value, or one this screen has no
 * choice for) it is added as a visible, disabled option, so a dropdown never shows blank for a value that is set.
 */
export function optionsWith(value: string | null | undefined, map: Record<string, string>): SelectOption[] {
  const options: SelectOption[] = Object.entries(map).map(([key, label]) => ({ value: key, label }));
  if (value && !(value in map)) options.push({ value, label: ALL_LABELS[value] ?? humanise(value), disabled: true });
  return options;
}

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

const dayStart = (value: Date) => new Date(value.getFullYear(), value.getMonth(), value.getDate());

/** A due date in words: "Today", "Tomorrow", "in 3 days", "Yesterday", "3 days ago", and the date itself past two weeks. */
export function dueWords(due: string | null | undefined, now: Date = new Date()): string {
  const match = due ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(due) : null;
  if (!match) return "";
  const days = Math.round((new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])).getTime() - dayStart(now).getTime()) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days === -1) return "Yesterday";
  if (Math.abs(days) > 14) return formatDay(due);
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
}

/** Past its day and still open. */
export function isLate(due: string | null | undefined, open: boolean, now: Date = new Date()): boolean {
  const match = due ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(due) : null;
  return open && Boolean(match) && new Date(Number(match![1]), Number(match![2]) - 1, Number(match![3])).getTime() < dayStart(now).getTime();
}
