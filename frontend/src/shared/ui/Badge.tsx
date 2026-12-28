import {
  CheckCircleIcon,
  InfoIcon,
  MinusCircleIcon,
  WarningCircleIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import type { ReactNode } from "react";

import { cn } from "./cn";

const tones = {
  neutral: { className: "bg-surface-subtle text-secondary", Icon: MinusCircleIcon },
  success: { className: "bg-sage text-success", Icon: CheckCircleIcon },
  warning: { className: "bg-warning-bg text-warning", Icon: WarningCircleIcon },
  danger: { className: "bg-danger-bg text-danger", Icon: XCircleIcon },
  info: { className: "bg-info-bg text-info", Icon: InfoIcon },
};

export type BadgeTone = keyof typeof tones;

/** Status label. The text carries the meaning; icon and color only reinforce it. */
export function Badge({ tone = "neutral", children }: { tone?: BadgeTone; children: ReactNode }) {
  const { className, Icon } = tones[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[12px] font-medium",
        className,
      )}
    >
      <Icon aria-hidden weight="duotone" size={15} />
      {children}
    </span>
  );
}
