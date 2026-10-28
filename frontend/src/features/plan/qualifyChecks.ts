/** The plan's test for a qualified meeting (FY27 comp plan and the BDR Training Manual), in the order the AE ticks it. */
export const CHECKS = [
  { key: "vp_attended", label: "Someone at VP level or above attended" },
  { key: "economic_buyer", label: "We know who the economic buyer is" },
  { key: "pain", label: "There's real pain that Beacon solves" },
  { key: "timeline", label: "They want to act within 6–8 months" },
  { key: "roi", label: "ROI is visible from their numbers" },
] as const;
