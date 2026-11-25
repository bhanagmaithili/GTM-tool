import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { EnrichmentSettings } from "@/shared/api/generated/model";
import { ProviderSpendCard } from "./ProviderSpendCard";

const api = vi.hoisted(() => ({ data: null as unknown, put: vi.fn(), options: [] as unknown[] }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), fetchQuery: vi.fn() }) }));
vi.mock("@/shared/api/generated/enrichment/enrichment", () => ({
  useGetEnrichmentSettings: (options: unknown) => {
    api.options.push(options);
    return { data: api.data, isLoading: false };
  },
  useGetProviderSpend: () => ({ data: { days: 30, rows: [], totals: {} }, isLoading: false }),
  useGetCrustdataBalance: () => ({ data: { connected: true, credits_left: 9406.5, message: null, used_24h: 0 }, isLoading: false }),
  useGetProspeoBalance: () => ({ data: { connected: true, credits_left: 1899, plan: "STARTER", message: null, used_24h: 0 }, isLoading: false }),
  putEnrichmentSettings: api.put,
  getEnrichmentSettings: vi.fn(),
  getGetEnrichmentSettingsQueryKey: () => ["enrichment-settings"],
}));

const view = (fields: Partial<EnrichmentSettings> = {}): EnrichmentSettings => ({
  order: { phone: ["moltsets", "apollo"], email: ["moltsets", "apollo"], linkedin_url: ["moltsets", "apollo"] }, phone_token_floor: 10, records_per_hour: 1000, alert_emails: [],
  phone_tokens_left: 92, phone_tokens_last: 92, phone_tokens_at: null, phone_tokens_source: "studio", phone_tokens_set_by: null, phone_tokens_stale: false, tokens_stale_hours: 24,
  apollo_fill_on: true, apollo_daily_alert: 600, apollo_credits_24h: 0, crustdata_fill_on: false, crustdata_daily_cap: 0, crustdata_credits_24h: 0, prospeo_fill_on: false, prospeo_credits_24h: 0, records_last_hour: 0, serving: { phone: true, email: true, linkedin_url: true },
  provider_alerts_on: false, moltsets_low_at: 30, exa_low_at: 50, no_success_runs: 5, exa_credits_left: null, ...fields,
});

describe("Contact data providers card", () => {
  beforeEach(() => {
    api.put.mockReset();
    api.options.length = 0;
  });

  it("shows the Apollo fill as the server says it is", () => {
    api.data = view({ apollo_fill_on: true });
    render(<ProviderSpendCard />);
    expect(screen.getByRole("switch", { name: "Apollo fills after Studio runs" }).getAttribute("aria-checked")).toBe("true");
  });

  it("says in words whether the fill is on or off, and its help text does not start by saying Off", () => {
    api.data = view({ apollo_fill_on: true });
    const { unmount } = render(<ProviderSpendCard />);
    expect(screen.getByTestId("apollo-fill-state").textContent).toBe("ON");
    expect(screen.getByText(/Turn it off and nothing is sent to Apollo/)).toBeTruthy();
    expect(screen.queryByText(/^Off, nothing is sent/)).toBeNull();
    unmount();
    api.data = view({ apollo_fill_on: false });
    render(<ProviderSpendCard />);
    expect(screen.getByTestId("apollo-fill-state").textContent).toBe("OFF");
  });

  it("marks an unsaved change", () => {
    api.data = view({ apollo_fill_on: true });
    render(<ProviderSpendCard />);
    fireEvent.click(screen.getByRole("switch", { name: "Apollo fills after Studio runs" }));
    expect(screen.getByTestId("apollo-fill-state").textContent).toBe("OFF");
    expect(screen.getByText(/not saved yet/)).toBeTruthy();
  });

  it("keeps its data fresh: no stale time, a refresh every 30 seconds and when the window is focused", () => {
    api.data = view();
    render(<ProviderSpendCard />);
    expect(api.options[0]).toEqual({ query: { staleTime: 0, refetchInterval: 30_000, refetchOnWindowFocus: true } });
  });

  it("saving something else never sends the Apollo switch, so it can't turn it back off", async () => {
    api.data = view({ apollo_fill_on: false });
    api.put.mockResolvedValue(view());
    render(<ProviderSpendCard />);
    fireEvent.change(screen.getByLabelText(/Also tell, when a provider fails/), { target: { value: "john@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    const sent = api.put.mock.calls[0][0] as Record<string, unknown>;
    expect(sent.alert_emails).toEqual(["john@beacon.li"]);
    expect("apollo_fill_on" in sent && sent.apollo_fill_on !== undefined).toBe(false);
  });

  it("sends the Apollo switch when this person moved it", async () => {
    api.data = view({ apollo_fill_on: false });
    api.put.mockResolvedValue(view({ apollo_fill_on: true }));
    render(<ProviderSpendCard />);
    fireEvent.click(screen.getByRole("switch", { name: "Apollo fills after Studio runs" }));
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    expect((api.put.mock.calls[0][0] as Record<string, unknown>).apollo_fill_on).toBe(true);
  });

  it("shows the Apollo daily alert level and what was used in the last 24 hours, and sends the level only when it was changed", async () => {
    api.data = view({ apollo_daily_alert: 600, apollo_credits_24h: 472 });
    api.put.mockResolvedValue(view());
    render(<ProviderSpendCard />);
    expect(screen.getByText(/472 used in the last 24 hours/)).toBeTruthy();
    expect(screen.getByText(/Emails Rakesh and John once a day.*never blocks/)).toBeTruthy();
    const level = screen.getByLabelText("Apollo daily alert level") as HTMLInputElement;
    expect(level.value).toBe("600");
    fireEvent.change(screen.getByLabelText(/Also tell, when a provider fails/), { target: { value: "a@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1));
    expect((api.put.mock.calls[0][0] as Record<string, unknown>).apollo_daily_alert).toBeUndefined();
    fireEvent.change(level, { target: { value: "900" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(2));
    expect((api.put.mock.calls[1][0] as Record<string, unknown>).apollo_daily_alert).toBe(900);
  });

  it("shows the provider heads-ups OFF by default, and sends the switch and levels only when this person changed them", async () => {
    api.data = view();
    api.put.mockResolvedValue(view());
    render(<ProviderSpendCard />);
    expect(screen.getByTestId("provider-alerts-state").textContent).toBe("OFF");
    expect((screen.getByLabelText("MoltSets low-balance level") as HTMLInputElement).value).toBe("30");
    expect(screen.getByText(/has not reported an Exa count yet/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Also tell, when a provider fails/), { target: { value: "a@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1));
    const first = api.put.mock.calls[0][0] as Record<string, unknown>;
    expect([first.provider_alerts_on, first.moltsets_low_at, first.exa_low_at, first.no_success_runs]).toEqual([undefined, undefined, undefined, undefined]);
    fireEvent.click(screen.getByRole("switch", { name: "Provider heads-ups" }));
    fireEvent.change(screen.getByLabelText("MoltSets low-balance level"), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(2));
    const second = api.put.mock.calls[1][0] as Record<string, unknown>;
    expect([second.provider_alerts_on, second.moltsets_low_at, second.exa_low_at]).toEqual([true, 40, undefined]);
  });
  it("shows the Crustdata switch off by default with the balance, and sends the switch and the cap only when they were changed", async () => {
    api.data = view({ crustdata_credits_24h: 41 });
    api.put.mockResolvedValue(view({ crustdata_fill_on: true, crustdata_daily_cap: 500 }));
    render(<ProviderSpendCard />);
    expect(screen.getByTestId("crustdata-fill-state").textContent).toBe("OFF");
    expect(screen.getByTestId("crustdata-balance").textContent).toContain("9,406.5");
    fireEvent.click(screen.getByRole("switch", { name: /Crustdata fills after Apollo/ }));
    fireEvent.change(screen.getByLabelText("Crustdata daily cap"), { target: { value: "500" } });
    expect(screen.getByTestId("crustdata-fill-state").textContent).toBe("ON");
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    const sent = api.put.mock.calls[0][0] as Record<string, unknown>;
    expect(sent.crustdata_fill_on).toBe(true);
    expect(sent.crustdata_daily_cap).toBe(500);
  });

  it("leaves the Crustdata switch and cap out of a save that didn't touch them", async () => {
    api.data = view({ crustdata_fill_on: true, crustdata_daily_cap: 300 });
    api.put.mockResolvedValue(view());
    render(<ProviderSpendCard />);
    fireEvent.change(screen.getByLabelText("Apollo daily alert level"), { target: { value: "700" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    const sent = api.put.mock.calls[0][0] as Record<string, unknown>;
    expect(sent.crustdata_fill_on).toBeUndefined();
    expect(sent.crustdata_daily_cap).toBeUndefined();
  });

  it("shows the Prospeo switch off by default with the balance and what was used, no cap and no end date, and sends the switch only when it was changed", async () => {
    api.data = view({ prospeo_credits_24h: 120 });
    api.put.mockResolvedValue(view({ prospeo_fill_on: true }));
    render(<ProviderSpendCard />);
    expect(screen.getByTestId("prospeo-fill-state").textContent).toBe("OFF");
    expect(screen.getByTestId("prospeo-balance").textContent).toContain("1,899");
    expect(screen.getByTestId("prospeo-balance").textContent).toContain("starter plan");
    expect(screen.getByTestId("prospeo-used").textContent).toContain("120 credits");
    expect(screen.queryByLabelText("Prospeo daily cap")).toBeNull();
    expect(screen.queryByRole("switch", { name: /Prospeo looks for mobiles/ })).toBeNull();
    fireEvent.click(screen.getByRole("switch", { name: /Prospeo fills after the others/ }));
    expect(screen.getByTestId("prospeo-fill-state").textContent).toBe("ON");
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    expect((api.put.mock.calls[0][0] as Record<string, unknown>).prospeo_fill_on).toBe(true);
  });

  it("leaves the Prospeo switch out of a save that didn't touch it", async () => {
    api.data = view({ prospeo_fill_on: true });
    api.put.mockResolvedValue(view());
    render(<ProviderSpendCard />);
    fireEvent.change(screen.getByLabelText("Apollo daily alert level"), { target: { value: "700" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    expect((api.put.mock.calls[0][0] as Record<string, unknown>).prospeo_fill_on).toBeUndefined();
  });
});
