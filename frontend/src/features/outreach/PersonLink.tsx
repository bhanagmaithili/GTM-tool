import type { MouseEvent } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/shared/lib/cn";

/** A person's name as a link to their page, wherever Review & send shows one. Inside a row that opens on click, the click goes to the page and does not also open the row. */
export function PersonLink({ id, name, className }: { id: string | null | undefined; name: string; className?: string }) {
  if (!id) return <span className={className}>{name}</span>;
  return (
    <Link to={`/prospects/${id}`} className={cn("hover:underline", className)} onClick={(event: MouseEvent) => event.stopPropagation()}>
      {name}
    </Link>
  );
}
