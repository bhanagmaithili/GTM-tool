import { ArrowLeft, Cable, Check } from "lucide-react";
import { useState } from "react";
import { Link, Navigate } from "react-router-dom";

import { useListMarketingConnections } from "@/shared/api/generated/marketing-connections/marketing-connections";
import { formatDateTime } from "@/shared/lib/format";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Badge, EmptyState, IconMark, Page, PageHeader, Select, Skeleton, Toolbar } from "@/shared/ui";
import { accountShown, KINDS, statusOf, visible } from "./connections";
import { LoadFailed } from "../NoAccess";

/** Workflows > Connections: where each research source, destination and ad platform stands. Status only (no keys here, no sign-in buttons); keys stay on Settings > Integrations. For marketing admins. */
export function ConnectionsPage() {
  const [kind, setKind] = useState("all");
  const [status, setStatus] = useState("all");
  const me = useMe().data;
  const allowed = !me || meCan(me, "marketing_admin"); // the server refuses everyone else too; this only keeps them from a page that cannot load
  const { data, isLoading, error } = useListMarketingConnections({ query: { staleTime: 60_000, enabled: allowed } });
  if (!allowed) return <Navigate to="/marketing" replace />;
  const rows = visible(data?.items ?? [], kind, status);

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Cable />
          </IconMark>
        }
        eyebrow={
          <Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <ArrowLeft className="size-3.5" /> Back
          </Link>
        }
        title="Connections"
        description="Research sources, destinations and ad platforms. A channel can only use what is connected. This page shows status only; keys are saved under Settings > Integrations."
      />
      <Toolbar>
        <Select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} className="w-auto">
          <option value="all">All kinds</option>
          {KINDS.map((k) => (
            <option key={k.value} value={k.value}>{k.label}</option>
          ))}
        </Select>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
          <option value="all">Any status</option>
          <option value="connected">Connected</option>
          <option value="needs_sign_in">Needs sign-in</option>
          <option value="not_connected">Not connected</option>
        </Select>
      </Toolbar>
      <div className="flex flex-col gap-6 px-4 py-5 md:px-6">
        {isLoading ? (
          <Skeleton className="h-48" />
        ) : error || !data ? (
          <LoadFailed error={error} title="Couldn't load the connections" />
        ) : rows.length === 0 ? (
          <EmptyState title="Nothing matches" description="Change the kind or the status above." />
        ) : (
          KINDS.filter((k) => rows.some((r) => r.kind === k.value)).map((k) => (
            <section key={k.value} aria-label={k.label} className="flex flex-col gap-2">
              <h2 className="text-sm font-medium">{k.label}</h2>
              <div className="overflow-x-auto rounded-lg border border-border bg-surface">
                <table className="block w-full text-sm md:table md:min-w-[44rem]">
                  <thead className="hidden md:table-header-group">
                    <tr className="text-left text-xs text-fg-muted">
                      <th className="px-4 py-2 font-normal">Tool</th>
                      <th className="px-2 py-2 font-normal">Connected account</th>
                      <th className="px-2 py-2 font-normal">Status</th>
                      <th className="px-2 py-2 font-normal">Last sync</th>
                      <th className="px-2 py-2 font-normal">Used by</th>
                      <th className="px-4 py-2 font-normal">What it can do</th>
                    </tr>
                  </thead>
                  <tbody className="block divide-y divide-line-subtle md:table-row-group">
                    {rows.filter((r) => r.kind === k.value).map((row) => {
                      const s = statusOf(row.status);
                      return (
                        <tr key={row.key} className="block px-4 py-3 align-top md:table-row md:p-0">
                          <td className="block py-0.5 font-medium md:table-cell md:px-4 md:py-2">{row.tool}</td>
                          <td className="block py-0.5 text-fg-muted md:table-cell md:px-2 md:py-2" title={accountShown(row).full ?? undefined}>
                            {accountShown(row).name}
                            {accountShown(row).id ? <span className="ml-2 text-xs whitespace-nowrap opacity-70">{accountShown(row).id}</span> : null}
                          </td>
                          <td className="block py-0.5 md:table-cell md:px-2 md:py-2">
                            <Badge tone={s.tone}>{s.label}</Badge>
                            {row.note ? <p className="mt-1 text-xs text-fg-muted">{row.note}</p> : null}
                          </td>
                          <td className="block py-0.5 text-fg-muted md:table-cell md:px-2 md:py-2 md:whitespace-nowrap"><span className="md:hidden">Last sync: </span>{row.last_sync ? formatDateTime(row.last_sync) : "Never"}</td>
                          <td className="block py-0.5 text-fg-muted md:table-cell md:px-2 md:py-2"><span className="md:hidden">Used by: </span>{row.used_by?.length ? row.used_by.join(", ") : "No channel yet"}</td>
                          <td className="block py-0.5 md:table-cell md:px-4 md:py-2">
                            <ul className="flex flex-wrap gap-x-3 gap-y-0.5 md:flex-col md:gap-0.5" aria-label={`What ${row.tool} can do`}>
                              {row.capabilities.map((c) => (
                                <li key={c.key} className={c.available ? "flex items-center gap-1.5" : "flex items-center gap-1.5 text-fg-subtle"} aria-disabled={!c.available}>
                                  {c.available ? <Check className="size-3.5 text-success" aria-hidden /> : <span className="inline-block size-3.5" aria-hidden />}
                                  <span className={c.available ? "" : "line-through decoration-transparent"}>{c.label}</span>
                                  {c.available ? null : <span className="sr-only"> (not available yet)</span>}
                                </li>
                              ))}
                            </ul>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          ))
        )}
      </div>
    </Page>
  );
}

export default ConnectionsPage;
