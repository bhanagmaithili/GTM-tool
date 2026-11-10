import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { AccountHoldView, PauseView } from "@/shared/api/generated/model";
import { FitmentReview, personalPauses, waitingForReview } from "./FitmentReview";

const pause = (name: string, review_status: string, scope = "account") => ({ scope, id: name, contact_id: name, contact_name: name, company_name: "Co", reason_label: "Not a fit", comment: "x", review_status }) as unknown as PauseView;
const hold = (name: string, review_status: string) => ({ id: name, company_id: name, company_name: name, reason_label: "Non-target", comment: "x", review_status }) as unknown as AccountHoldView;
const view = (paused: PauseView[], holds: AccountHoldView[]) => render(<MemoryRouter><FitmentReview paused={paused} holds={holds} onChanged={() => undefined} /></MemoryRouter>);

describe("Waiting for Fitment Review", () => {
  it("shows only what is waiting for Annie, and nothing once it is approved", () => {
    view([pause("Pending Pat", "pending"), pause("Approved Ann", "approved")], [hold("Held Co", "pending"), hold("Done Co", "approved")]);
    expect(screen.getByRole("region", { name: "Waiting for Fitment Review" })).toBeInTheDocument();
    expect(screen.getByText("Pending Pat")).toBeInTheDocument();
    expect(screen.getByText("Held Co")).toBeInTheDocument();
    expect(screen.queryByText("Approved Ann")).toBeNull();
    expect(screen.queryByText("Done Co")).toBeNull();
  });

  it("leaves a pause of one campaign in Paused and out of the account review", () => {
    view([pause("Solo Sam", "pending", "person")], []);
    expect(screen.queryByRole("region", { name: "Waiting for Fitment Review" })).toBeNull();
    expect(personalPauses([pause("Solo Sam", "approved", "person"), pause("Acct Ann", "approved")]).map((row) => row.contact_name)).toEqual(["Solo Sam"]);
  });

  it("is not shown when everything is decided", () => {
    view([pause("Approved Ann", "approved")], [hold("Done Co", "approved")]);
    expect(screen.queryByRole("region", { name: "Waiting for Fitment Review" })).toBeNull();
    expect(waitingForReview([pause("a", "approved")], [hold("b", "sent_back")])).toBe(0);
    expect(waitingForReview([pause("a", "pending")], [hold("b", "pending")])).toBe(2);
  });
});
