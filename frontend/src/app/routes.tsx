import type { ComponentType } from "react";
import { Link, Navigate, type RouteObject } from "react-router";

import { CasesScreen } from "../features/cases/CasesScreen";
import { App } from "./App";
import { ErrorScreen } from "./ErrorScreen";
import { ScreenMessage } from "./ScreenMessage";
import { CASES_PATH, CHOOSE_CASE_PATH, CHOOSE_RUN_PATH, navigation, type Screen } from "./screens";

function UnavailableScreen({ title, unavailable }: Screen) {
  return (
    <ScreenMessage title={title} status="Not available in this profile">
      <p>{unavailable}</p>
    </ScreenMessage>
  );
}

/** Screens with real content. Every other one says why it is unavailable. */
const builtScreens: Partial<Record<string, ComponentType<Screen>>> = {
  [CASES_PATH]: CasesScreen,
};

const goToCases = (
  <Link to={CASES_PATH} className="inline-flex min-h-11 items-center text-forest underline">
    Go to Cases
  </Link>
);

const screenRoutes: RouteObject[] = navigation
  .flatMap((group) => group.screens)
  .map((screen) => {
    const BuiltScreen = builtScreens[screen.path] ?? UnavailableScreen;
    return { path: screen.path, element: <BuiltScreen {...screen} /> };
  });

const messageRoutes: RouteObject[] = [
  { index: true, element: <Navigate to={CASES_PATH} replace /> },
  {
    path: CHOOSE_CASE_PATH,
    element: (
      <ScreenMessage title="Evidence map" status="No case selected">
        <p>The map shows the evidence of one case. Choose a case first.</p>
        {goToCases}
      </ScreenMessage>
    ),
  },
  {
    path: CHOOSE_RUN_PATH,
    element: (
      <ScreenMessage title="Live execution" status="No run selected">
        <p>This screen follows one run. Start or open a run from its case.</p>
        {goToCases}
      </ScreenMessage>
    ),
  },
  {
    path: "*",
    element: (
      <ScreenMessage title="Page not found" status="Not found">
        <p>This address does not match any screen.</p>
        {goToCases}
      </ScreenMessage>
    ),
  },
];

export function createRoutes(fixture: boolean, screens = screenRoutes): RouteObject[] {
  return [
    {
      path: "/",
      element: <App fixture={fixture} />,
      errorElement: (
        <main className="p-6">
          <ErrorScreen />
        </main>
      ),
      // The inner boundary keeps the navigation when only the screen fails.
      children: [{ errorElement: <ErrorScreen />, children: [...screens, ...messageRoutes] }],
    },
  ];
}
