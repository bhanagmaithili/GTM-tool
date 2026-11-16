import { useGetShareKitSummary } from "@/shared/api/generated/share-kit/share-kit";

/** Marketing's view: how many copied and how many said I shared it, by team. */
export function TeamTally() {
  const summary = useGetShareKitSummary({ query: { staleTime: 30_000 } }).data;
  if (!summary || summary.teams.length === 0) return <p className="text-sm text-fg-muted">Nobody has copied or shared anything yet.</p>;
  return (
    <section aria-label="Shared by team" className="rounded-lg border border-border bg-surface px-4 py-3">
      <p className="mb-1 text-sm font-medium">Shared by team</p>
      <ul className="flex flex-col gap-0.5 text-sm text-fg-muted">
        {summary.teams.map((team) => (
          <li key={team.team}>
            {team.label}: {team.shared_people} said they shared, {team.copies} copies
          </li>
        ))}
      </ul>
    </section>
  );
}
