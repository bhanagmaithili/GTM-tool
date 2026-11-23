import { useCan } from "@/shared/session/me";
import { GoodiesInventory } from "./logistics";

/** The Events page's Setup tab: what is entered once for every event. Today that is the goodies inventory (what we own, and where it is). */
export function SetupTab() {
  const canEdit = useCan("manage_event_logistics");
  return (
    <div className="flex min-w-0 flex-col gap-4" data-tour="events-setup">
      <p className="max-w-3xl text-sm text-fg-muted">
        Enter what we own once, here. Each event takes its goodies from this list on its own Logistics tab, and what it takes is counted here straight away.
      </p>
      <section aria-label="Goodies inventory" className="rounded-lg border border-line bg-surface px-4 py-3">
        <h2 className="mb-2 text-sm font-medium text-fg">Goodies inventory</h2>
        <GoodiesInventory canEdit={canEdit} />
      </section>
    </div>
  );
}
