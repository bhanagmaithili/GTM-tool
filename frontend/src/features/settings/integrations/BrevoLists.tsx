import { useBrevoListsAndSenders } from "@/shared/api/generated/marketing-tool-connections/marketing-tool-connections";
import { formatNumber } from "@/shared/lib/format";
import { Button } from "@/shared/ui";

/** Brevo's contact lists and configured senders, read only. Nothing is read until the button is pressed; nothing is changed or sent in Brevo. */
export function BrevoLists() {
  const lists = useBrevoListsAndSenders({ query: { enabled: false, retry: false } });
  const view = lists.data;
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <span>
        <Button size="sm" variant="secondary" disabled={lists.isFetching} onClick={() => void lists.refetch()}>
          {lists.isFetching ? "Reading…" : "Show lists and senders"}
        </Button>
      </span>
      {lists.isError ? <p role="status" className="text-sm">Couldn't read Brevo. Try again.</p> : null}
      {view && !view.ok ? <p role="status" className="text-sm">{view.message ?? "Couldn't read Brevo."}</p> : null}
      {view?.ok ? (
        <div className="flex flex-col gap-2 text-sm">
          <div>
            <p className="font-medium">Lists</p>
            {view.lists.length ? (
              <ul>{view.lists.map((l) => <li key={l.id}>{l.id}: {l.name} ({formatNumber(l.size)} contacts)</li>)}</ul>
            ) : <p className="text-fg-muted">Brevo has no lists.</p>}
          </div>
          <div>
            <p className="font-medium">Senders</p>
            {view.senders.length ? (
              <ul>{view.senders.map((s) => <li key={`${s.id ?? s.email}`}>{s.name} &lt;{s.email}&gt;, {s.active ? "active" : "not active"}</li>)}</ul>
            ) : <p className="text-fg-muted">Brevo has no senders.</p>}
          </div>
        </div>
      ) : null}
    </div>
  );
}
