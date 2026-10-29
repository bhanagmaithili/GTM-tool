/** Where this build of the extension points: the CRM people sign in to, and its API. extension/build.mjs sets both. */
export const CRM_URL: string = import.meta.env.VITE_CRM_URL ?? "http://localhost:18080";
export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:18000";

/** Which CRM this build talks to, for the pill in the header. */
export const ENV_LABEL = CRM_URL.includes("localhost") ? "Local" : CRM_URL.includes("staging") ? "Staging" : "CRM";
