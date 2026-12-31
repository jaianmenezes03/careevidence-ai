import { describeCode } from "./labels";

interface ActionListProps {
  id: string;
  title: string;
  description: string;
  codes: string[];
}

/** Plain text on purpose: there is nothing to turn on or off. */
export function ActionList({ id, title, description, codes }: ActionListProps) {
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <p className="mb-3 text-secondary">{description}</p>
      {codes.length === 0 ? (
        <p>The server listed nothing here. That does not mean that something is allowed.</p>
      ) : (
        <ul aria-labelledby={id} className="list-disc pl-5">
          {codes.map((code) => (
            <li key={code} className="wrap-anywhere">
              {describeCode(code)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
