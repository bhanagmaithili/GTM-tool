/** "Jane Doe, VP Global PS": the agent writes attendees as free-form objects, so only the strings count. */
export function attendeeList(attendees: Record<string, unknown>[] | null | undefined): string[] {
  return (attendees ?? []).map((person) => [person.name, person.title].filter((part) => typeof part === "string" && part).join(", ")).filter(Boolean);
}
