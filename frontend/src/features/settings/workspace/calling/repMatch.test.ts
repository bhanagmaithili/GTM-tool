import { describe, expect, it } from "vitest";

import type { CallingRep } from "@/shared/api/generated/model";
import { suggestedUser, suggestions } from "./repMatch";

const rep = (over: Partial<CallingRep> = {}): CallingRep => ({
  user: { id: "u1", name: "Dyuthith" }, email: "Dyuthith@beacon.li", aircall_user_id: null, aircall_user_email: null, aircall_number_id: null, aircall_number: null, set_up: false, ...over,
});
const users = [{ id: 5, name: "Dyuthith Din", email: "dyuthith@beacon.li" }, { id: 6, name: "Jacob", email: "jacob@beacon.li" }];

describe("suggested Aircall users", () => {
  it("matches an unsaved rep by email, ignoring case", () => {
    expect(suggestedUser(rep(), users)?.id).toBe(5);
  });
  it("never suggests over a saved user", () => {
    expect(suggestedUser(rep({ aircall_user_id: 6, aircall_user_email: "jacob@beacon.li" }), users)).toBeNull();
    expect(suggestions([rep({ aircall_user_id: 6 }), rep({ user: { id: "u2", name: "Mo" }, email: "mo@beacon.li" })], users)).toEqual([]);
  });
});
