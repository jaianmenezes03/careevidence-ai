import type { Draft } from "../api/proposed/drafts";

/** Why this person cannot mark the draft as reviewed. Shows nothing when they can. */
export function ReviewBlockers({ review }: { review: Draft["review"] }) {
  const { allowed_decisions: allowed, blockers } = review;
  if (blockers.length > 0) {
    return (
      <>
        <p>This draft cannot be marked as reviewed yet:</p>
        <ul className="mt-2 list-disc pl-5">
          {blockers.map(({ requirement_id: id, reason }) => (
            <li key={`${id ?? ""}: ${reason}`} className="wrap-anywhere">
              {id && `${id}: `}
              {reason}
            </li>
          ))}
        </ul>
      </>
    );
  }
  if (allowed.includes("ACCEPT_DRAFT")) return null;
  return <p>With your current access, you cannot mark this draft as reviewed.</p>;
}
