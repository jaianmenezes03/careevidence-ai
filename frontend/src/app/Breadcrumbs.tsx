import { CaretRightIcon } from "@phosphor-icons/react";
import { Link } from "react-router";

import type { NavigationGroup, Screen } from "./screens";
import { LongId } from "../shared/ui/LongId";

interface BreadcrumbsProps {
  group: NavigationGroup;
  /** Missing on a landing page that asks for a case or run. */
  screen: Screen | undefined;
  /** Case or run in the address. */
  recordId: string | undefined;
}

export function Breadcrumbs({ group, screen, recordId }: BreadcrumbsProps) {
  const trail = [recordId, screen?.title].filter((label) => label !== undefined);
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-x-2">
        <li>
          <Link
            to={group.landing}
            className="inline-flex min-h-11 items-center text-secondary underline-offset-4 hover:text-ink hover:underline"
          >
            {group.label}
          </Link>
        </li>
        {trail.map((label, index) => (
          <li
            key={label}
            className="flex min-w-0 items-center gap-2"
            {...(index === trail.length - 1 ? { "aria-current": "page" as const } : {})}
          >
            <CaretRightIcon aria-hidden size={12} className="shrink-0" />
            <span className="min-w-0">
              <LongId>{label}</LongId>
            </span>
          </li>
        ))}
      </ol>
    </nav>
  );
}
