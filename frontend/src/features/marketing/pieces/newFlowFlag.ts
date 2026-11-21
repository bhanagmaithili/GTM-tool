/** STUB until CP1's channel contract is pushed. The real answer is "this piece's channel has the new flow switched on" (a per-channel flag, off by default). Until then nothing is on: the rich editor is built and tested but unreachable from the screens, and every piece keeps the old Edit tab. When the contract lands this file is replaced by a read of the channel record; callers do not change. */
const STUB_NEW_FLOW_ON = false;

export function isNewFlowPiece(_piece: { kind: string }): boolean {
  return STUB_NEW_FLOW_ON;
}
