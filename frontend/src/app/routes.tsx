import type { ComponentType } from "react";
import { Link, Navigate, type RouteObject } from "react-router";

import { CasesScreen } from "../features/cases/CasesScreen";
import { EvaluationsScreen } from "../features/evaluations/EvaluationsScreen";
import { CitationScreen } from "../features/evidence/CitationScreen";
import { EvidenceScreen } from "../features/evidence/EvidenceScreen";
import { PermissionsScreen } from "../features/governance/PermissionsScreen";
import { MapScreen } from "../features/map/MapScreen";
import { RetrievalScreen } from "../features/retrieval/RetrievalScreen";
import { ChooseRun } from "../features/runs/ChooseRun";
import { ReplayScreen } from "../features/runs/ReplayScreen";
import { RunScreen } from "../features/runs/RunScreen";
import { UsageScreen } from "../features/usage/UsageScreen";
import { App } from "./App";
import { ErrorScreen } from "./ErrorScreen";
import { ScreenMessage } from "./ScreenMessage";
import {
  CASES_PATH,
  CHOOSE_CASE_PATH,
  CHOOSE_RUN_PATH,
  CITATION_PATH,
  EVALUATIONS_PATH,
  EVIDENCE_PATH,
  MAP_PATH,
  navigation,
  PERMISSIONS_PATH,
  REPLAY_PATH,
  RETRIEVAL_PATH,
  ROUTING_PATH,
  RUN_PATH,
  type Screen,
} from "./screens";
import { UnavailableScreen } from "./UnavailableScreen";

/** Screens with real content. Every other one says why it is unavailable. */
const builtScreens: Partial<Record<string, ComponentType<Screen>>> = {
  [CASES_PATH]: CasesScreen,
  [CITATION_PATH]: CitationScreen,
  // These keep their "unavailable" text, because they have data only in the fixture build.
  [EVIDENCE_PATH]: EvidenceScreen,
  [MAP_PATH]: MapScreen,
  [RUN_PATH]: RunScreen,
  [REPLAY_PATH]: ReplayScreen,
  [RETRIEVAL_PATH]: RetrievalScreen,
  [EVALUATIONS_PATH]: EvaluationsScreen,
  [ROUTING_PATH]: UsageScreen,
  [PERMISSIONS_PATH]: PermissionsScreen,
};

const goToCases = (
  <Link to={CASES_PATH} className="inline-flex min-h-11 items-center text-forest underline">
    Go to Cases
  </Link>
);

const screenRoutes: RouteObject[] = navigation
  .flatMap(({ screens, extraScreens = [] }) => [...screens, ...extraScreens])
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
        <p>The map shows the evidence of one run. Open it from the evidence review of a case.</p>
        {goToCases}
      </ScreenMessage>
    ),
  },
  { path: CHOOSE_RUN_PATH, element: <ChooseRun /> },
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
