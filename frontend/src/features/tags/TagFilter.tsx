import { useQuery } from "@tanstack/react-query";

import { listTags } from "@/shared/api/generated/tags/tags";
import { MultiSelect } from "@/shared/ui";

/** Cut a list by tag: my tags and the team's shared ones. Not shown until there is a tag to pick. */
export function TagFilter({ value, onChange }: { value: string[]; onChange: (value: string[]) => void }) {
  const tags = useQuery({ queryKey: ["tags"], queryFn: () => listTags(), staleTime: 60_000 });
  if (!tags.data?.length && !value.length) return null;
  const options = (tags.data ?? []).map((tag) => ({ value: tag.id, label: tag.mine ? tag.name : `${tag.name} (${tag.owner ?? "team"})` }));
  return <MultiSelect label="Tag" options={options} value={value} onChange={onChange} />;
}
