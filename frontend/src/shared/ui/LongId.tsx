import { Fragment } from "react";

/**
 * An ID or a code of the API. In a narrow place it breaks after "_", "." or "/", and in the middle
 * of a word only when that word alone does not fit. The text itself does not change, so a copy, a
 * search and a screen reader get the exact ID.
 */
export function LongId({ children }: { children: string }) {
  const parts = children.split(/(?<=[_./])(?=[^_./])/);
  return (
    // "break-all" of a parent would ignore the places marked here.
    <span className="wrap-anywhere [word-break:normal]">
      {parts.map((part, index) => (
        <Fragment key={index}>
          {index > 0 && <wbr />}
          {part}
        </Fragment>
      ))}
    </span>
  );
}
