import { ArrowDownIcon, ArrowUpIcon } from "@phosphor-icons/react";

import type { RankChange } from "./compareResults";

/** Without a color for up or down: a higher rank is not a better answer by itself. */
export function RankChangeText({ change, other }: { change: RankChange; other: string }) {
  switch (change.kind) {
    case "not-retrieved":
      return <>Not retrieved by {other}</>;
    case "same":
      return <>Same rank</>;
    case "moved": {
      const up = change.places > 0;
      const Icon = up ? ArrowUpIcon : ArrowDownIcon;
      return (
        <>
          <Icon aria-hidden size={14} className="mr-1 inline" />
          {up ? "Up" : "Down"} {Math.abs(change.places)}, from {change.from}
        </>
      );
    }
  }
}
