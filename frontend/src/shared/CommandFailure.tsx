import { ApiError, type ApiErrorKind, errorKind } from "../api/errors";
import { errorMessages, isDenied, isRefused } from "./QueryView";
import { Badge } from "./ui/Badge";

interface CommandFailureProps {
  error: Error;
  /** The API answered that it did nothing. */
  refused: string;
  /** No answer, so the command may have worked. */
  unconfirmed: string;
  /** Why trying again is safe. */
  retry: string;
  messages?: Partial<Record<ApiErrorKind, string>>;
}

/** Says whether a failed command did nothing or is only not confirmed. */
export function CommandFailure(props: CommandFailureProps) {
  const { error, refused, unconfirmed, retry, messages = {} } = props;
  const kind = errorKind(error);
  const problem = error instanceof ApiError ? error.problem : undefined;
  return (
    <div role="alert" className="flex flex-col items-start gap-2">
      <Badge tone="danger">{isDenied(kind) ? "No access" : "Error"}</Badge>
      <p>
        {isRefused(kind) ? refused : unconfirmed} {messages[kind] ?? errorMessages[kind]}
      </p>
      {!isRefused(kind) && <p>{retry}</p>}
      {problem && <p className="break-all text-secondary">Reference: {problem.trace_id}</p>}
    </div>
  );
}
