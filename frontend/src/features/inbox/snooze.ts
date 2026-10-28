/** When a snoozed item comes back, as the three choices the inbox offers. */
export function snoozeOptions(now: Date = new Date()): { label: string; until: Date }[] {
  const at9 = (days: number) => {
    const d = new Date(now);
    d.setDate(d.getDate() + days);
    d.setHours(9, 0, 0, 0);
    return d;
  };
  const toMonday = ((8 - now.getDay()) % 7) || 7;
  return [
    { label: "In an hour", until: new Date(now.getTime() + 60 * 60_000) },
    { label: "Tomorrow at 9", until: at9(1) },
    { label: "Next Monday at 9", until: at9(toMonday) },
  ];
}
