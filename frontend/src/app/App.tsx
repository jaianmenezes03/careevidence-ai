import { BookOpenIcon } from "@phosphor-icons/react";
import { useLayoutEffect, useRef } from "react";
import { Link, matchPath, Outlet, ScrollRestoration, useLocation } from "react-router";

import { Badge } from "../shared/ui/Badge";
import { Breadcrumbs } from "./Breadcrumbs";
import { GroupNavigation, MainNavigation, MobileMenu } from "./Navigation";
import { CASES_PATH, navigation } from "./screens";

function findLocation(pathname: string) {
  for (const group of navigation) {
    for (const screen of [...group.screens, ...(group.extraScreens ?? [])]) {
      const match = matchPath(screen.path, pathname);
      if (match) {
        const { caseId, runId, evidenceId } = match.params;
        return { group, screen, recordId: caseId ?? runId ?? evidenceId };
      }
    }
  }
  const group = navigation.find(({ landing }) => matchPath(landing, pathname));
  return { group, screen: undefined, recordId: undefined };
}

/** Application shell: everything around the current screen. */
export function App({ fixture }: { fixture: boolean }) {
  const { pathname } = useLocation();
  const { group, screen, recordId } = findLocation(pathname);
  const main = useRef<HTMLElement>(null);
  const previousPath = useRef(pathname);

  const focusMain = () => {
    main.current?.focus({ preventScroll: true });
  };

  // Without a page load, a screen reader would not notice the new screen. The focus moves together
  // with the screen: a later move could take it from a control that the person already uses.
  useLayoutEffect(() => {
    if (previousPath.current === pathname) return;
    previousPath.current = pathname;
    focusMain();
  }, [pathname]);

  return (
    <>
      <a
        href="#main"
        className="sr-only z-10 rounded-sm bg-surface px-4 py-3 text-ink focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="border-b border-line bg-canvas">
        {fixture && (
          <p
            role="note"
            className="bg-warning-bg px-3.5 py-2 font-medium text-warning compact:px-5 desktop:px-7"
          >
            Fixture data. Nothing on this page comes from the CareEvidence API.
          </p>
        )}
        <div className="flex min-h-14 items-center justify-between gap-4 border-b border-line px-3.5 compact:justify-start compact:gap-10 compact:px-5 desktop:px-7">
          <Link
            to={CASES_PATH}
            className="inline-flex min-h-11 items-center gap-2 font-editorial text-[20px] font-semibold text-ink"
          >
            <BookOpenIcon aria-hidden weight="duotone" size={26} />
            CareEvidence AI
          </Link>
          <MainNavigation current={group} />
          <MobileMenu current={group} onNavigate={focusMain} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-6 px-3.5 pt-1 pb-2 compact:pb-1 compact:px-5 desktop:px-7">
          {group && <Breadcrumbs group={group} screen={screen} recordId={recordId} />}
          <GroupNavigation current={group} />
          <Badge tone="info">Synthetic workspace</Badge>
        </div>
      </header>
      <main
        id="main"
        ref={main}
        tabIndex={-1}
        className="px-3.5 py-6 outline-none compact:px-5 desktop:px-7"
      >
        <Outlet />
      </main>
      <ScrollRestoration />
    </>
  );
}
