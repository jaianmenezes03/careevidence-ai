import { Link } from "react-router";

import { Button } from "../shared/ui/Button";
import { ScreenMessage } from "./ScreenMessage";
import { CASES_PATH } from "./screens";

/** Shows no error details: they could carry record data. React Router logs them. */
export function ErrorScreen() {
  return (
    <div role="alert">
      <ScreenMessage title="Something went wrong" status="Error" tone="danger">
        <p>This screen stopped working. Reload the page to try again.</p>
        <div className="flex flex-wrap items-center gap-4">
          <Button
            variant="primary"
            onClick={() => {
              window.location.reload();
            }}
          >
            Reload page
          </Button>
          <Link to={CASES_PATH} className="inline-flex min-h-11 items-center text-forest underline">
            Go to Cases
          </Link>
        </div>
      </ScreenMessage>
    </div>
  );
}
