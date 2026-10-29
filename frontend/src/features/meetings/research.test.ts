import { describe, expect, it } from "vitest";

import { angle, competitors, hunterPeople, recordingInsights, safeUrl, stakeholders } from "./research";

describe("meeting research readers", () => {
  it("keeps only web links", () => {
    expect(safeUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl(42)).toBeNull();
  });

  it("reads stakeholder cards and skips malformed ones", () => {
    const research = { attendee_intelligence: { stakeholder_cards: [{ name: "Kim", role_label: "Buyer", questions_to_ask: ["Who signs?", 3], linkedin_url: "data:x" }, "junk"] } };
    expect(stakeholders(research)).toEqual([{ name: "Kim", title: "Buyer", persona: null, status: null, linkedin: null, focus: null, talkTrack: null, questions: ["Who signs?"] }]);
  });

  it("merges the web run's competitors with the account's, once each", () => {
    const merged = competitors({ competitive_landscape: [{ title: "Rocketlane", url: "https://rocketlane.com" }] }, { competitive_landscape_v2: [{ name: "rocketlane" }, { name: "In-house build", summary: "Their AI team" }] });
    expect(merged.map((item) => item.title)).toEqual(["Rocketlane", "In-house build"]);
  });

  it("falls back from the meeting's snapshot to the account's ICP research", () => {
    expect(angle(null, { icp_analysis: { beacon_angle: "Capacity", pain_points: ["Slipped go-lives"] } })).toMatchObject({ angle: "Capacity", pains: ["Slipped go-lives"] });
    expect(angle({}, {})).toBeNull();
  });

  it("reads Hunter's people in either shape", () => {
    expect(hunterPeople({ hunter_contacts: { contacts: [{ first_name: "Ana", last_name: "Diaz", position: "VP PS" }] } }, null)).toEqual([{ name: "Ana Diaz", title: "VP PS", email: null, linkedin: null }]);
  });

  it("turns a tl;dv transcript into speaker lines", () => {
    const insights = recordingInsights({ transcript: [{ speaker: "Kim", text: "Go-lives slip." }], action_items: [{ text: "Send scope" }] });
    expect(insights?.transcript).toBe("Kim: Go-lives slip.");
    expect(insights?.actionItems).toEqual(["Send scope"]);
  });

  it("reads the transcript and highlights the way the sync stores them, wrapped in data", () => {
    const insights = recordingInsights({
      transcript: { data: [{ speaker: "Kim", text: "Go-lives slip.", startTime: 0, endTime: 4 }] },
      highlights: { meetingId: "m1", data: [{ text: "UAT drags", topic: { title: "Delivery" } }] },
    });
    expect(insights?.transcript).toBe("Kim: Go-lives slip.");
    expect(insights?.highlights).toEqual(["UAT drags"]);
  });
});
