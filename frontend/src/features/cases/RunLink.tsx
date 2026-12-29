import { generatePath, Link } from "react-router";

import { RUN_PATH } from "../../app/screens";

export function RunLink({ runId }: { runId: string }) {
  return (
    <Link
      to={generatePath(RUN_PATH, { runId })}
      className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
    >
      Open live execution
    </Link>
  );
}
