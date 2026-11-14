import type { ReactNode } from "react";

import { Card, CardBody, CardHeader } from "@/shared/ui";

export function Section({
  title,
  note,
  children,
  tour,
}: {
  title: string;
  note: string;
  children: ReactNode;
  tour?: string;
}) {
  return (
    <Card data-tour={tour}>
      <CardHeader title={title} />
      <CardBody className="flex flex-col gap-3">
        <p className="text-xs text-fg-muted">{note}</p>
        {children}
      </CardBody>
    </Card>
  );
}

export function Tiles({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">{children}</div>
  );
}
