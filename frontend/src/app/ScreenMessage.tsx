import type { ReactNode } from "react";

import { Badge, type BadgeTone } from "../shared/ui/Badge";
import { useDocumentTitle } from "../shared/useDocumentTitle";

interface ScreenMessageProps {
  title: string;
  status: string;
  tone?: BadgeTone;
  children: ReactNode;
}

/** A whole screen that has a message instead of data. */
export function ScreenMessage({ title, status, tone = "neutral", children }: ScreenMessageProps) {
  useDocumentTitle(title);

  return (
    <div className="flex max-w-[640px] flex-col items-start gap-3">
      <h1>{title}</h1>
      <Badge tone={tone}>{status}</Badge>
      {children}
    </div>
  );
}
