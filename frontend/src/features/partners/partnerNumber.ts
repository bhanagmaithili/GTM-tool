import { formatNumber } from "@/shared/lib/format";

/** A count for the partner analytics page; fields the API leaves out when zero read as 0. */
export const n = (value: number | undefined) => formatNumber(value ?? 0);
