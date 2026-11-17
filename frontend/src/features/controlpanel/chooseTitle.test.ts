import { describe, expect, it } from "vitest";

import { chooseTitle } from "./chooseTitle";

describe("the Assign dialog title", () => {
  it("never doubles 'the' when the role label already starts with it", () => {
    expect(chooseTitle("The product reviewer")).toBe("Choose the product reviewer");
    expect(chooseTitle("the account owner")).toBe("Choose the account owner");
    expect(chooseTitle("Account owner")).toBe("Choose the Account owner");
    expect(chooseTitle("The product reviewer")).not.toMatch(/the the/i);
  });
});
