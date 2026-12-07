import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { HowTheyCameIn } from "./HowTheyCameIn";

const person = (marketing_attribution: Record<string, string> | undefined) => ({ id: "p1", marketing_attribution }) as unknown as ProspectDetail;

describe("HowTheyCameIn", () => {
  it("shows the channel the CRM placed them in, the UTMs and the ad click ID", () => {
    render(<HowTheyCameIn prospect={person({ touch_channel: "Google Ads", touch_group: "Paid", utm_source: "google", utm_medium: "cpc", gclid: "Cj0KCQ-AbC", landing_page_url: "https://beacon.li/demo" })} />);
    expect(screen.getByText("Google Ads · Paid")).toBeTruthy();
    expect(screen.getByText("Google click ID")).toBeTruthy();
    expect(screen.getByText("Cj0KCQ-AbC")).toBeTruthy();
    expect(screen.getByText("UTM source")).toBeTruthy();
  });
  it("says just Direct when the group is the channel, and shows nothing when no first touch was kept", () => {
    const direct = render(<HowTheyCameIn prospect={person({ touch_channel: "Direct", touch_group: "Direct" })} />);
    expect(screen.getByText("Direct")).toBeTruthy();
    direct.unmount();
    render(<HowTheyCameIn prospect={person(undefined)} />);
    expect(screen.queryByLabelText("How they came in")).toBeNull();
  });
});
