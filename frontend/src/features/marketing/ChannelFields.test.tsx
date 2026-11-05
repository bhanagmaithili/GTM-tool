import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PicklistOption } from "@/shared/api/generated/model";
import { ChannelFields } from "./ChannelFields";

const me = vi.hoisted(() => ({ viewingAs: false }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { is_admin: false, impersonated_by: me.viewingAs ? "an-admin" : null, view_only: Boolean(me.viewingAs) } }) }));

const CHANNELS: PicklistOption[] = [
  { value: "linkedin_ads", label: "LinkedIn Ads", items: ["Q4 Lead Gen", "Webinar"] },
  { value: "google_ads", label: "Google Ads", items: [] },
  { value: "other", label: "Other", flags: { needs_detail: true }, items: null },
  { value: "events", label: "Events", flags: { needs_event: true }, items: null },
];

function Harness({ initial = "", invalid = false }: { initial?: string; invalid?: boolean }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <ChannelFields value={value} onChange={setValue} channels={CHANNELS} events={["CS Summit"]} invalid={invalid} />
      <output aria-label="Stored">{value}</output>
    </>
  );
}

function show(props: { initial?: string; invalid?: boolean } = {}) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Harness {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const stored = () => screen.getByLabelText("Stored").textContent;

describe("ChannelFields", () => {
  beforeEach(() => {
    me.viewingAs = false;
  });

  it("offers a channel's own options next and stores both", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText("Channel"), "linkedin_ads");
    expect(stored()).toBe("linkedin_ads");

    await userEvent.selectOptions(screen.getByLabelText("LinkedIn Ads option"), "Q4 Lead Gen");

    expect(stored()).toBe("linkedin_ads:Q4 Lead Gen");
  });

  it("says the option is missing once a save was tried", () => {
    show({ initial: "linkedin_ads", invalid: true });
    expect(screen.getByText("Pick the LinkedIn Ads option")).toBeInTheDocument();
  });

  it("asks nothing more for a channel without options, and the event for Events", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText("Channel"), "google_ads");
    expect(screen.queryByLabelText(/option$/)).not.toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Channel"), "events");
    await userEvent.selectOptions(screen.getByLabelText("Event"), "CS Summit");

    expect(stored()).toBe("events:CS Summit");
  });

  it("lets a description be typed word by word", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText("Channel"), "other");

    await userEvent.type(screen.getByLabelText("Which channel"), "Partner referral");

    expect(screen.getByLabelText("Which channel")).toHaveValue("Partner referral");
    expect(stored()).toBe("other:Partner referral");
  });

  it("keeps a saved option the list no longer has", () => {
    show({ initial: "linkedin_ads:Q3 Retargeting" });
    expect(screen.getByLabelText("LinkedIn Ads option")).toHaveValue("Q3 Retargeting");
  });

  it("links anyone signed in to where the lists are edited, as in main", () => {
    show();
    expect(screen.getByRole("link", { name: "Edit channels and their options" })).toHaveAttribute("href", "/settings/fields?field=deal.marketing_source");
  });

  it("doesn't offer editing while viewing as someone", () => {
    me.viewingAs = true;
    show();
    expect(screen.queryByText("Edit channels and their options")).not.toBeInTheDocument();
  });
});
