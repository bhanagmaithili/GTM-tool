/** The gap an AI answers piece closes (hand D adds `gap` to the piece detail; read through a cast until the generated client has it, then drop the cast). */
export interface PieceGap { id: string; question: string; engine: string | null; cited_instead: string[]; first_seen: string | null; seen_weeks: number | null; url: string }
export const gapOf = (piece: object): PieceGap | null => (piece as { gap?: PieceGap | null }).gap ?? null;
