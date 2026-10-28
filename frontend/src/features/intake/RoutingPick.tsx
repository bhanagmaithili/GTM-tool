import { Route } from "lucide-react";

import type { InboundLead } from "@/shared/api/generated/model";
import { Field, Select, Skeleton } from "@/shared/ui";
import type { useLeadRouting, Where } from "./useRouting";

type Routing = ReturnType<typeof useLeadRouting>;

/** Where a new company is based (routing goes by the account's country), and who the lead goes to, with why. */
export function RoutingPick({ lead, isNew, routing }: { lead: InboundLead; isNew: boolean; routing: Routing }) {
  const s = routing.suggestion.data;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface-raised p-3">
      {isNew ? (
        <Field
          label="The company is based"
          hint={lead.country ? `The form said ${lead.country}; that's where the person is, so check the company.` : "Routing goes by where the company is based."}
        >
          <Select value={routing.where} onChange={(event) => routing.setWhere(event.target.value as Where)}>
            <option value="">Pick one…</option>
            <option value="us">In the US</option>
            <option value="outside_us">Outside the US</option>
          </Select>
        </Field>
      ) : null}
      {routing.suggestion.isLoading ? (
        <Skeleton className="h-9" />
      ) : (
        <div className="flex flex-col gap-1.5">
          <p className="flex items-start gap-1.5 text-sm text-fg">
            <Route className="mt-0.5 size-4 shrink-0 text-fg-muted" aria-hidden />
            <span>
              {s?.assignee ? (
                <>
                  Goes to <span className="font-medium">{s.assignee.name}</span>. {s.detail}
                </>
              ) : (
                (s?.detail ?? "Pick who gets it.")
              )}
            </span>
          </p>
          <Select aria-label="Who gets this lead" value={routing.picked ?? ""} onChange={(event) => routing.pick(event.target.value || null)}>
            <option value="">{s?.assignee ? `${s.assignee.name} (suggested)` : "Pick a rep…"}</option>
            {routing.people
              .filter((person) => person.id !== s?.assignee?.id)
              .map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name} ({person.role.toUpperCase()})
                </option>
              ))}
          </Select>
        </div>
      )}
    </div>
  );
}
