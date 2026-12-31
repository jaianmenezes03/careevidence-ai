import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { RetrievalApi, RetrievalOptions } from "../../api/proposed/retrieval";
import { QueryView } from "../../shared/QueryView";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { findProblem, readChoice } from "./choice";
import { ChoiceForm } from "./ChoiceForm";
import { retrievalQueries } from "./retrievalQueries";
import { VariantComparison } from "./VariantComparison";

interface RetrievalLabProps {
  api: RetrievalApi;
  title: string;
}

export function RetrievalLab({ api, title }: RetrievalLabProps) {
  useDocumentTitle(title);
  const { workspaceId } = useApi();
  const query = useQuery(retrievalQueries.options(api, workspaceId));
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative results of two ways to search the same sources. The API does not provide them
        yet, so they say nothing about the quality of a variant.
      </p>
      <QueryView query={query} subject="list of cases and variants">
        {(options) => <ChosenComparison api={api} options={options} />}
      </QueryView>
    </div>
  );
}

function ChosenComparison({ api, options }: { api: RetrievalApi; options: RetrievalOptions }) {
  const [params] = useSearchParams();
  if (options.cases.length === 0 || options.variants.length < 2) {
    return <p>There is nothing to compare in this workspace yet.</p>;
  }
  const choice = readChoice(params, options);
  const problem = findProblem(choice, options);
  return (
    <>
      <ChoiceForm options={options} choice={choice} />
      {problem ? <p role="status">{problem}</p> : <VariantComparison api={api} choice={choice} />}
    </>
  );
}
