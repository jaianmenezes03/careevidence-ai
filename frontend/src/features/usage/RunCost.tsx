import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { RunUsage, UsageApi } from "../../api/proposed/usage";
import { QueryView } from "../../shared/QueryView";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { CallTable } from "./CallTable";
import { ComponentTable } from "./ComponentTable";
import { summarizeCosts } from "./costs";
import { CostTotals } from "./CostTotals";
import { UsageFacts } from "./UsageFacts";
import { usageQuery } from "./usageQuery";

interface RunCostProps {
  api: UsageApi;
  title: string;
  runId: string;
}

export function RunCost({ api, title, runId }: RunCostProps) {
  useDocumentTitle(title);
  const { workspaceId } = useApi();
  const query = useQuery(usageQuery(api, workspaceId, runId));
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative cost of one run. The API does not provide it yet, and no model was called.
      </p>
      <QueryView query={query} subject="cost of the run">
        {(usage) => <Ledger usage={usage} />}
      </QueryView>
    </div>
  );
}

function Ledger({ usage }: { usage: RunUsage }) {
  const summary = summarizeCosts(usage);
  return (
    <>
      <UsageFacts usage={usage} summary={summary} />
      {summary.calls.length === 0 ? (
        <p>No call to a model is recorded. That does not mean that the run cost nothing.</p>
      ) : (
        <>
          <CostTotals usage={usage} summary={summary} />
          <ComponentTable components={summary.components} />
          <CallTable calls={summary.calls} />
        </>
      )}
    </>
  );
}
