import { useGetLog } from "@/shared/api/generated/marketing-abm/marketing-abm";
import { formatDay } from "@/shared/lib/format";
import { Skeleton } from "@/shared/ui";

/** An account's tier log: every change, approval, exclusion and setup, with who and when. */
export function AbmLog({ accountId }: { accountId: string }) {
  const { data, isLoading } = useGetLog(accountId);
  if (isLoading) return <Skeleton className="mt-2 h-10" />;
  return (
    <ul className="mt-2 space-y-1 border-l border-line-subtle pl-3 text-xs text-fg-muted">
      {(data ?? []).map((line, i) => (
        <li key={i}>
          {formatDay(line.at)}: {line.text}
          {line.by_name ? ` (${line.by_name})` : ""}
        </li>
      ))}
    </ul>
  );
}
