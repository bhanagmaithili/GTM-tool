import { type SlotBrief } from "./planApi";
import { type PublishedPiece, type VoicePerson } from "./researchToolsApi";

export const isFounderChannel = (channel: string | null | undefined) => /founder|leader/i.test(channel ?? "");
export const KIND = { article: "Blog", case_study: "Case study", page: "Page", comparison_page: "Comparison", newsletter: "Newsletter" } as Record<string, string>;
/** The ways to turn one published piece into a LinkedIn post. A carousel, a poll or a picture is only planned here (the creative is made by hand). */
export const COMPANY_ANGLES: [string, string][] = [
  ["Short post", "A short post (under 600 characters): the one idea from the piece, plainly, with a line that sends the reader to the full piece."],
  ["Longer caption", "A longer caption: the main argument of the piece in a few short paragraphs, then the link to read more."],
  ["Carousel outline", "A carousel of 6 to 8 slides, one idea each, ending with a slide that links to the piece. Write the outline and the words for each slide; the design is made by hand."],
  ["Poll", "A poll built from the piece's main insight: one question, 3 or 4 short options, and a comment that links to the piece."],
  ["Static creative", "One image that carries the key number or insight from the piece in a few words, with a short caption that links to it."],
];
export const PERSON_ANGLES: [string, string][] = [
  ["One point from it", "Take ONE specific point from the piece and talk about it in the first person, then link back to the full piece. Not a summary of the whole article."],
  ["Sales or customer view", "The same topic from the sales or customer side: what a customer conversation or an implementation pain point looks like, and where the piece helps."],
  ["Banner with a personal caption", "Use the piece's banner with a personal caption: why this matters to the person posting, in their own words, with the link."],
  ["Infographic from one insight", "An infographic idea from one insight in the piece: name the insight, the 3 to 5 things the picture shows, and a short caption that links to the piece."],
];

/** The brief a click makes: the piece's title as the topic, the chosen angle (and, for a person's post, that person's own topics), the source named in the notes, a call to action to read the piece, and the piece's approved facts as proof points. Nothing is saved until the author saves the brief. */
export function repurposed(brief: SlotBrief, piece: PublishedPiece, angle: [string, string], person: VoicePerson | null): Partial<SlotBrief> {
  const who = person ? ` Write it as ${person.name}.${person.topics.length ? ` They speak on: ${person.topics.join(", ")}.` : ""}` : "";
  const source = `Repurposed from “${piece.title}” (${KIND[piece.kind] ?? piece.kind}, ${piece.published_on}): ${piece.url}`;
  return {
    topic: piece.title.slice(0, 300),
    angle: `${angle[0]}: ${angle[1]}${who}`,
    notes: [brief.notes?.split("\n").filter((l) => !l.startsWith("Repurposed from")).join("\n").trim(), source].filter(Boolean).join("\n").slice(0, 4000),
    cta: "Read the full piece",
    proof_text: [...new Set([...(brief.proof_text ?? []), ...piece.facts])].slice(0, 10),
  };
}
