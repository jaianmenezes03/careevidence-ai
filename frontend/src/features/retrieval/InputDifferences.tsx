import { Badge } from "../../shared/ui/Badge";
import { type InputDifference, inputLabels } from "./compareResults";

interface InputDifferencesProps {
  differences: InputDifference[];
  baseline: string;
  challenger: string;
}

/** Why two results cannot be compared. The lists stay, without a change of rank. */
export function InputDifferences({ differences, baseline, challenger }: InputDifferencesProps) {
  return (
    <div role="status" className="mb-6 flex flex-col items-start gap-2">
      <Badge tone="warning">Not comparable</Badge>
      <p>The two variants did not search the same thing, so this page shows no change of rank.</p>
      <ul className="list-disc pl-5">
        {differences.map((item) => (
          <li key={item.name} className="break-words">
            {inputLabels[item.name]}: {item.baseline} in {baseline}, {item.challenger} in{" "}
            {challenger}
          </li>
        ))}
      </ul>
    </div>
  );
}
