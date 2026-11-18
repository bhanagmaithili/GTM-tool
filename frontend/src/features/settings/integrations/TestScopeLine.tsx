import type { ToolTestResult } from "@/shared/api/generated/model";

/** Under a successful Test connection: whether the token can also do what the next step needs (post, change campaigns). Only shown when the server worked it out from the sign-in answer. */
export function TestScopeLine({ result }: { result: ToolTestResult }) {
  if (!result.ok || !result.write_note) return null;
  return <p role="status" className={result.can_write === false ? "text-sm text-amber-600" : "text-sm"}>Can read: yes. {result.write_note}</p>;
}
