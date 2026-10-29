import type { Band } from "./pricing";

/** The chart palette's first three colours, one per band, used for the dot by each input and the mix bar. */
export const BAND_FILL: Record<Band, string> = { onshore: "fill-series-1", nearshore: "fill-series-2", offshore: "fill-series-3" };
export const BAND_DOT: Record<Band, string> = { onshore: "bg-series-1", nearshore: "bg-series-2", offshore: "bg-series-3" };
