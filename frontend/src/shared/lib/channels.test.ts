import { describe, expect, it } from "vitest";

import type { PicklistOption } from "@/shared/api/generated/model";
import { channelFilterOptions, channelLabel, channelProblem, filedChannel, isChannelComplete, parseChannel, secondChoices, secondKind, serializeChannel, tidyChannel } from "./channels";

const channels: PicklistOption[] = [
  { value: "linkedin_ads", label: "LinkedIn Ads", items: ["Q4 Lead Gen", "Webinar"] },
  { value: "google_ads", label: "Google Ads", items: [] },
  { value: "other", label: "Other", flags: { needs_detail: true }, items: null },
  { value: "events", label: "Events", flags: { needs_event: true }, items: null },
];
const linkedin = channels[0];

describe("marketing channels", () => {
  it("reads a channel and its option, leaving older free text whole", () => {
    expect(parseChannel("linkedin_ads:Q4 Lead Gen")).toEqual({ base: "linkedin_ads", detail: "Q4 Lead Gen" });
    expect(parseChannel("events:CS Summit, London")).toEqual({ base: "events", detail: "CS Summit, London" });
    expect(parseChannel("google_ads")).toEqual({ base: "google_ads", detail: "" });
    expect(parseChannel("Partner: Acme")).toEqual({ base: "Partner: Acme", detail: "" });
    expect(parseChannel(null)).toEqual({ base: "", detail: "" });
  });

  it("knows what each channel asks for next", () => {
    expect(channels.map((channel) => secondKind(channel))).toEqual(["option", "none", "text", "event"]);
    // A saved option on a channel whose list was emptied still shows, so it can be cleared.
    expect(secondKind(channels[1], "Spring promo")).toBe("option");
    expect(secondKind(undefined)).toBe("none");
  });

  it("writes values the way the legacy app stores them", () => {
    expect(serializeChannel("linkedin_ads", "Webinar", channels)).toBe("linkedin_ads:Webinar");
    expect(serializeChannel("linkedin_ads", "", channels)).toBe("linkedin_ads");
    expect(serializeChannel("events", "", channels)).toBe("events:");
    expect(serializeChannel("other", "Partner referral", channels)).toBe("other:Partner referral");
    expect(serializeChannel("", "x", channels)).toBe("");
  });

  it("keeps a description as it's typed, spaces and all, and tidies it for saving", () => {
    // Every keystroke goes through parse and serialize: the space before "referral" must survive.
    let value = "other:";
    for (const typed of "Partner referral") value = serializeChannel("other", parseChannel(value).detail + typed, channels);
    expect(value).toBe("other:Partner referral");
    expect(serializeChannel("other", "Partner ", channels)).toBe("other:Partner ");
    expect(tidyChannel("other:  Partner   referral ")).toBe("other:Partner referral");
    expect(tidyChannel("linkedin_ads:Webinar")).toBe("linkedin_ads:Webinar");
    expect(tidyChannel("google_ads")).toBe("google_ads");
    expect(tidyChannel("other: ")).toBe("other:");
    expect(tidyChannel("")).toBe("");
    expect(channelProblem("other:   ", channels)).toBe("Say which channel");
    expect(channelLabel("other: Partner referral ", channels)).toBe("Other · Partner referral");
  });

  it("needs a channel's option once it has some, as the legacy app checks new leads", () => {
    expect(isChannelComplete("linkedin_ads", channels)).toBe(false);
    expect(channelProblem("linkedin_ads", channels)).toBe("Pick the LinkedIn Ads option");
    expect(isChannelComplete("linkedin_ads:Webinar", channels)).toBe(true);
    expect(isChannelComplete("google_ads", channels)).toBe(true); // no options yet: the channel is enough
    expect(channelProblem("events:", channels)).toBe("Pick the event");
    expect(channelProblem("other:", channels)).toBe("Say which channel");
    expect(channelProblem("", channels)).toBe("Pick the channel they came from");
    expect(isChannelComplete("google_ads", undefined)).toBe(false); // still loading
  });

  it("offers a saved choice the list no longer has", () => {
    expect(secondChoices(linkedin, [], "Q3 Retargeting")).toEqual(["Q3 Retargeting", "Q4 Lead Gen", "Webinar"]);
    expect(secondChoices(linkedin, [], "Webinar")).toEqual(["Q4 Lead Gen", "Webinar"]);
    expect(secondChoices(channels[3], ["CS Summit"], "")).toEqual(["CS Summit"]);
  });

  it("labels a stored value with the workspace's names", () => {
    expect(channelLabel("linkedin_ads:Q4 Lead Gen", channels)).toBe("LinkedIn Ads · Q4 Lead Gen");
    expect(channelLabel("events:CS Summit", channels)).toBe("Events · CS Summit");
    expect(channelLabel("google_ads", channels)).toBe("Google Ads");
    expect(channelLabel("podcast", channels)).toBe("Podcast");
    expect(channelLabel("", channels)).toBe("");
  });

  it("offers each channel for filtering, followed by its options, and Events by the events given", () => {
    expect(channelFilterOptions(channels, ["CS Summit"]).map((option) => option.value)).toEqual([
      "linkedin_ads",
      "linkedin_ads:Q4 Lead Gen",
      "linkedin_ads:Webinar",
      "google_ads",
      "other",
      "events",
      "events:CS Summit",
    ]);
    expect(channelFilterOptions(channels)[1].label).toBe("LinkedIn Ads · Q4 Lead Gen");
    expect(channelFilterOptions(undefined)).toEqual([]);
  });

  it("files a lead whose channel is where it came from (Website) under Other, and leaves real channels alone", () => {
    expect(filedChannel("Website", channels)).toBe("other:Website");
    expect(filedChannel(null, channels)).toBe("other:Website");
    expect(filedChannel("google_ads", channels)).toBe("google_ads");
    expect(filedChannel("linkedin_ads:Q4 Lead Gen", channels)).toBe("linkedin_ads:Q4 Lead Gen");
    expect(filedChannel("other:Partner referral", channels)).toBe("other:Partner referral");
    expect(filedChannel("Website", undefined)).toBe("Website"); // the channel list has not loaded: nothing to compare with
  });
});
