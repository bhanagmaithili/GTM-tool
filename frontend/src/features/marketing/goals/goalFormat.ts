import { isApiError } from "@/shared/api/http";

export const problem = (error: unknown, fallback: string) => (isApiError(error) ? error.message : fallback);
export const day = (value: string) => new Date(`${value}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
