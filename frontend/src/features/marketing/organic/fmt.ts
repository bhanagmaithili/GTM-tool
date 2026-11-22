/** "15 Nov" and "17 Nov 16:14", in India time (the team's clock), from an ISO string; "" when there is none. */
const zone = "Asia/Kolkata";
export const day = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: zone }) : "");
export const dayTime = (iso?: string | null) => (iso ? `${day(iso)} ${new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: zone })}` : "");
export const weekday = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString("en-GB", { weekday: "long", timeZone: zone }) : "");
export const num = (n: number | null | undefined) => (n === null || n === undefined ? "Not read yet" : n.toLocaleString("en-GB"));
export const weekdayDay = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: zone }) : "");
export const clock = (iso?: string | null) => (iso ? `${new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: zone })} IST` : "");
