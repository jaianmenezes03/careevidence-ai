export interface Screen {
  title: string;
  /** Route pattern. A test checks each one against the design contract. */
  path: string;
  /** Why the screen has no content yet; left out once it is built. Never invent the data. */
  unavailable?: string;
}

export interface NavigationGroup {
  label: string;
  /** Works without a case or run, unlike some of the screens below it. */
  landing: string;
  /** Second-level links. Screens that need a case or run ID are reached from their parent. */
  links: { label: string; to: string }[];
  screens: Screen[];
  /** Screens that the design contract does not have. */
  extraScreens?: Screen[];
}

export const CASES_PATH = "/cases";
/** The selected case lives in the address, so a link opens the same case. */
export const CASE_PARAM = "case";
export const EVIDENCE_PATH = "/cases/:caseId/evidence";
/** The run whose draft the evidence review shows. */
export const RUN_PARAM = "run";
/** The requirement it opens and the citation it shows, so a link shows the same evidence. */
export const REQUIREMENT_PARAM = "requirement";
export const CITATION_PARAM = "citation";
export const MAP_PATH = "/knowledge/evidence/:caseId";
/** One citation by its ID, without a case: the API does not say which cases use it. */
export const CITATION_PATH = "/evidence/:evidenceId";
export const RUN_PATH = "/ai-lab/runs/:runId";
export const CHOOSE_CASE_PATH = "/knowledge/evidence";
export const CHOOSE_RUN_PATH = "/ai-lab/runs";
export const REPLAY_PATH = "/ai-lab/replay";
export const EVALUATIONS_PATH = "/ai-lab/evaluations";
export const RETRIEVAL_PATH = "/ai-lab/retrieval";
/** With RUN_PARAM, the cost of that run. */
export const ROUTING_PATH = "/ai-lab/routing";

/** With RUN_PARAM, what that run may do. */
export const PERMISSIONS_PATH = "/governance/permissions";

export const navigation: NavigationGroup[] = [
  {
    label: "Cases",
    landing: CASES_PATH,
    links: [],
    screens: [
      { title: "Evidence inbox", path: CASES_PATH },
      {
        title: "Evidence review",
        path: EVIDENCE_PATH,
        unavailable: "The API does not provide drafts yet.",
      },
    ],
    extraScreens: [{ title: "Citation", path: CITATION_PATH }],
  },
  {
    label: "Knowledge",
    landing: CHOOSE_CASE_PATH,
    links: [],
    screens: [
      {
        title: "Evidence map",
        path: MAP_PATH,
        unavailable: "The API does not provide the links between claims and sources yet.",
      },
    ],
  },
  {
    label: "AI Lab",
    landing: CHOOSE_RUN_PATH,
    links: [
      { label: "Live execution", to: CHOOSE_RUN_PATH },
      { label: "Retrieval", to: RETRIEVAL_PATH },
      { label: "Evaluations", to: EVALUATIONS_PATH },
      { label: "Routing", to: ROUTING_PATH },
    ],
    screens: [
      {
        title: "Live execution",
        path: RUN_PATH,
        unavailable: "The API does not provide run status or events yet.",
      },
      {
        title: "Retrieval laboratory",
        path: RETRIEVAL_PATH,
        unavailable: "The API does not provide retrieval comparisons yet.",
      },
      {
        title: "Evaluation studio",
        path: EVALUATIONS_PATH,
        unavailable: "The API does not provide evaluation reports yet.",
      },
      {
        title: "Model routing & FinOps",
        path: ROUTING_PATH,
        unavailable: "The API does not provide routing decisions or usage records yet.",
      },
    ],
    extraScreens: [
      {
        title: "Recorded run",
        path: REPLAY_PATH,
        unavailable: "This profile has no recorded run.",
      },
    ],
  },
  {
    label: "Governance",
    landing: PERMISSIONS_PATH,
    links: [],
    screens: [
      {
        title: "Permissions & human review",
        path: PERMISSIONS_PATH,
        unavailable: "The API does not provide permissions, reviews or audit events yet.",
      },
    ],
  },
];
