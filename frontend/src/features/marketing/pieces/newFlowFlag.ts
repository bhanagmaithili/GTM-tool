/** Whether a piece is on the new content flow. The server decides it (the piece's channel has mp_channel.new_flow on, matched through the channel registry; off for every channel until the cutover), so this only reads the piece. */
export function onNewFlow(piece: { new_flow?: boolean }): boolean {
  return piece.new_flow === true;
}

/** Whether the rich editor opens: the piece is on the new flow and its editor is rich (its own choice, else the channel's Editor setting, else rich). Anything else keeps the old Edit boxes. */
export function isNewFlowPiece(piece: { new_flow?: boolean; rich_editor?: boolean }): boolean {
  return onNewFlow(piece) && piece.rich_editor !== false;
}
