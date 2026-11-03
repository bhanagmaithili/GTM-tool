import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { theirClock } from "@/shared/lib/zones";
import { TheirTime } from "./TheirTime";

vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useGetTheirTimes: () => ({ data: [] }) }));

// A Tuesday: 4:12 pm in New York, 2:42 am Wednesday in India.
const NOW = new Date("2026-11-03T21:12:00Z");

const show = (node: React.ReactNode) => render(<MemoryRouter>{node}</MemoryRouter>);

describe("their time, before anything's sent", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("says their time and where", () => {
    show(<TheirTime timezone="America/New_York" />);
    expect(screen.getByText(/Their time: 4:12 pm Tue, US Eastern \(New York\)/)).toBeInTheDocument();
    expect(screen.queryByText(/after hours there/)).toBeNull();
  });

  it("says when it's after hours there", () => {
    show(<TheirTime timezone="Asia/Kolkata" />);
    expect(screen.getByText(/2:42 am Wed, India \(Kolkata\)/)).toBeInTheDocument();
    expect(screen.getByText(/after hours there/)).toBeInTheDocument();
  });

  it("says when a queued email goes, in their time and yours", () => {
    show(<TheirTime timezone="America/New_York" goesAt="2026-11-04T14:05:00Z" />);
    expect(screen.getByText(/Goes out 9:05 am their time \(.* yours\)/)).toBeInTheDocument();
  });

  it("says when it isn't known, with where to set it, and never stops anything", () => {
    show(<TheirTime timezone={null} prospectId="p1" />);
    expect(screen.getByText(/Time zone unknown/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Set it" })).toHaveAttribute("href", "/prospects/p1");
  });

  it("reads weekends as after hours", () => {
    expect(theirClock("America/New_York", new Date("2026-11-07T15:00:00Z"))?.afterHours).toBe(true);
    expect(theirClock("not a zone")).toBeNull();
  });
});
