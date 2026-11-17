/** The role label already starts with "The" ("The product reviewer"), so the title must not add another. */
export const chooseTitle = (label: string) => `Choose the ${label.replace(/^the\s+/i, "")}`;
