import { request } from "./core";

export type EventTagResult = { event: string; contacts_changed: number; companies_changed: number };

export const eventsApi = {
  /** Every event name currently tagged on any prospect or account. */
  list: () => request<string[]>("/api/v1/events"),
  /** Add (or remove) one event on selected prospects/accounts. Adding to
   *  prospects also tags their accounts unless includeCompanies is false. */
  tag: (data: { event: string; contactIds?: string[]; companyIds?: string[]; action?: "add" | "remove"; includeCompanies?: boolean }) =>
    request<EventTagResult>("/api/v1/events/tag", {
      method: "POST",
      body: JSON.stringify({
        event: data.event,
        contact_ids: data.contactIds ?? [],
        company_ids: data.companyIds ?? [],
        action: data.action ?? "add",
        include_companies: data.includeCompanies ?? true,
      }),
    }),
};

export type EventOptionsSaved = { options: string[]; renamed_records: number };

export type ChannelOption = { value: string; label: string; /** The channel's own options (second dropdown). */ items?: string[] };

/** The shared, editable marketing channel list (deal "Marketing lead" + Marketing Inbound forms). */
export const channelOptionsApi = {
  list: () => request<{ options: ChannelOption[] }>("/api/v1/events/channels"),
  /** Existing channels keep their `value`; a new channel omits it. */
  save: (options: { value?: string; label: string }[]) =>
    request<{ options: ChannelOption[] }>("/api/v1/events/channels", {
      method: "PUT",
      body: JSON.stringify({ options }),
    }),
};

/** Edit one channel's own option list (the second dropdown). Renames carry through to records. */
export const channelItemsApi = {
  save: (key: string, items: string[], renames: { from_name: string; to_name: string }[]) =>
    request<{ options: ChannelOption[] }>(`/api/v1/events/channels/${encodeURIComponent(key)}/items`, {
      method: "PUT",
      body: JSON.stringify({ items, renames }),
    }),
};

/** The shared, editable event list behind every "pick an event" dropdown. */
export const eventOptionsApi = {
  list: () => request<{ options: string[] }>("/api/v1/events/options"),
  save: (options: string[], renames: { from_name: string; to_name: string }[]) =>
    request<EventOptionsSaved>("/api/v1/events/options", {
      method: "PUT",
      body: JSON.stringify({ options, renames }),
    }),
};
