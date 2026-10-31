import type { JobView } from "@/shared/api/generated/model";

interface RepLine {
  name: string;
  [key: string]: string | number;
}
interface LargeGroup {
  size: number;
  who: string;
  emails?: string[];
}

const words = (key: string) => key.replace(/_/g, " ");

/** What's behind a job's counts, for reading later (spec 31.5, 31.6, 31.7). It doesn't hold anything up. */
export function JobReport({ job }: { job: JobView }) {
  const reps = (job.report.by_rep ?? []) as RepLine[];
  const groups = (job.report.largest_groups ?? []) as LargeGroup[];
  const shared = (job.report.shared_list ?? []) as string[];
  const across = (job.report.across_domains_list ?? []) as { size: number; who: string; domains?: string[] }[];
  const overlaps = (job.report.overlaps ?? []) as { company: string; owner: string | null; reps: string[] }[];
  const reasons = (job.report.left_out_by_reason ?? {}) as Record<string, number>;
  const baseline = (job.report.baseline ?? {}) as Record<string, { expected: number; found: number; difference: number }>;
  const columns = reps.length ? ["name", ...Object.keys(reps[0]).filter((key) => key !== "name")] : [];
  if (!reps.length && !groups.length && !shared.length && !across.length && !overlaps.length && !Object.keys(reasons).length && !Object.keys(baseline).length) return null;
  return (
    <details className="text-xs text-fg-muted">
      <summary className="cursor-pointer">Details</summary>
      <div className="mt-2 flex flex-col gap-3">
        {Object.keys(baseline).length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  {["Table", "In the dump", "Now", "Difference"].map((heading) => (
                    <th key={heading} className="pr-3 font-medium whitespace-nowrap">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Object.entries(baseline).map(([table, row]) => (
                  <tr key={table}>
                    <td className="pr-3 whitespace-nowrap">{words(table)}</td>
                    <td className="pr-3 tabular-nums">{row.expected}</td>
                    <td className="pr-3 tabular-nums">{row.found}</td>
                    <td className="pr-3 tabular-nums">{row.difference}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {reps.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  {columns.map((key) => (
                    <th key={key} className="pr-3 font-medium whitespace-nowrap">
                      {key === "name" ? "Rep" : words(key)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {reps.map((rep) => (
                  <tr key={rep.name}>
                    {columns.map((key) => (
                      <td key={key} className="pr-3 whitespace-nowrap tabular-nums">
                        {rep[key]}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {Object.keys(reasons).length ? (
          <p className="break-words">Left out: {Object.entries(reasons).map(([key, value]) => `${value} ${words(key)}`).join(", ")}</p>
        ) : null}
        {groups.length ? (
          <div>
            <p className="font-medium">Largest merge groups</p>
            <ul>
              {groups.map((group) => (
                <li key={`${group.who}-${group.size}`} className="break-words">
                  {group.size} records: {group.who}
                  {group.emails?.length ? ` (${group.emails.join(", ")})` : ""}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {shared.length ? <p className="break-words">Shared addresses, not merged: {shared.join(", ")}</p> : null}
        {overlaps.length ? (
          <div>
            <p className="font-medium text-fg">Accounts on more than one rep's sheet. The CRM's owner stays the owner.</p>
            <ul className="mt-1 flex flex-col gap-1">
              {overlaps.map((item) => (
                <li key={item.company} className="break-words">
                  {item.company}: {item.reps.join(", ")}. Owner: {item.owner ?? "nobody"}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {across.length ? (
          <div>
            <p className="font-medium text-fg">Across company domains with no matching LinkedIn link, not merged</p>
            <ul className="mt-1 flex flex-col gap-1">
              {across.map((group) => (
                <li key={`${group.who}-${group.size}`} className="break-words">
                  {group.size} records: {group.who} ({(group.domains ?? []).join(", ")})
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </details>
  );
}
