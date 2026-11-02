export const FROM_MY_DAY = { backTo: "/my-day", backLabel: "My day" };
export const dealHref = (id: string) => `/deals/${id}?tab=cycle`;

/** "3d overdue", "Today 15:00", "Thu 15:00": the wording the rest of the CRM uses, shorter. */
export function dueFrom(label: string): string {
  return label.replace(/(\d+) days overdue/, "$1d overdue");
}
