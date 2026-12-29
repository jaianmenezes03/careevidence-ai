import type { ApiErrorKind } from "../../api/errors";
import { CommandFailure } from "../../shared/CommandFailure";

const messages: Partial<Record<ApiErrorKind, string>> = {
  unauthorized: "You are not signed in, or your role cannot review drafts.",
  conflict:
    "The draft changed, or someone else decided first. What you wrote is kept on this page. Read the current draft before you decide again.",
};

export function ReviewFailure({ error }: { error: Error }) {
  return (
    <CommandFailure
      error={error}
      refused="Your decision was not recorded."
      unconfirmed="Your decision is not confirmed."
      retry="Trying again does not record it twice."
      messages={messages}
    />
  );
}
