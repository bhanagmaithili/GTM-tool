import { getTagsOn } from "@/shared/api/generated/tags/tags";

const BATCH = 5000;

/** Each person's tag names, "; " apart, for an export: the viewer's own and the team's shared ones (the server never returns anyone's private tag). */
export async function tagNamesFor(prospectIds: string[]): Promise<Map<string, string>> {
  const names = new Map<string, string>();
  for (let from = 0; from < prospectIds.length; from += BATCH) {
    const on = await getTagsOn({ account_ids: [], prospect_ids: prospectIds.slice(from, from + BATCH) });
    for (const [id, tags] of Object.entries(on.prospects)) names.set(id, tags.map((tag) => tag.name).join("; "));
  }
  return names;
}
