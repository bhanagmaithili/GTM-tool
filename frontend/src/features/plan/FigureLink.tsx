import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** A Quota figure as a link to the list it counts. A zero stays plain text, so nothing opens an empty list. */
export function FigureLink({ to, count, children }: { to: string | undefined; count: number; children: ReactNode }) {
  if (!to || !(count > 0)) return <>{children}</>;
  return (
    <Link to={to} className="underline decoration-line underline-offset-2 hover:decoration-fg">
      {children}
    </Link>
  );
}
