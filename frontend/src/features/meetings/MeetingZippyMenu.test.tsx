import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { MeetingZippyMenu } from "./MeetingZippyMenu";

vi.mock("@/features/zippy/AskZippy", () => ({ AskZippy: ({ documents }: { documents: { label: string }[] }) => <p>{documents.map((document) => document.label).join(", ") || "No documents"}</p> }));

const options = { types: [], zippy_documents: [{ value: "mom", label: "Minutes of meeting", hint: "Draft the minutes for {account}." }] } as unknown as MeetingOptions;
const meeting = (deal: unknown) => ({ id: "m1", title: "Acme demo", attendees: [], account: { id: "a1", name: "Acme" }, scheduled_at: null, type: null, deal }) as unknown as MeetingDetail;

describe("documents from Zippy on a meeting", () => {
  it("stays out of the way on a deal, where the Deal Assistant writes them", () => {
    render(<MeetingZippyMenu meeting={meeting({ id: "d1", name: "Acme", stage: "demo_done" })} options={options} />);
    expect(screen.getByText("No documents")).toBeInTheDocument();
  });

  it("offers them when there's no deal", () => {
    render(<MeetingZippyMenu meeting={meeting(null)} options={options} />);
    expect(screen.getByText("Minutes of meeting")).toBeInTheDocument();
  });
});
