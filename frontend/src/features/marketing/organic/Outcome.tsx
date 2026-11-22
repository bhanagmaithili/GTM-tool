import { Link } from "react-router-dom";

import { Notice } from "./Notice";
import type { Said } from "./said";

/** Shows what a button press came to (see said.ts). */
export function Outcome({ said }: { said: Said | null }) {
  if (!said) return null;
  return <Notice tone={said.tone}>{said.text}{said.to ? <> <Link className="underline" to={said.to}>{said.link ?? "Open"}</Link></> : null}</Notice>;
}
