const format = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

const preciseFormat = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
  fractionalSecondDigits: 1,
  timeZone: "UTC",
});

interface TimestampProps {
  value: string;
  /** With seconds, for events that are close to each other. */
  precise?: boolean;
}

/** Always UTC, so two reviewers never read different times for the same record. */
export function Timestamp({ value, precise = false }: TimestampProps) {
  const date = new Date(value);
  // An unreadable value is shown as received, never guessed.
  if (Number.isNaN(date.getTime())) return <span>{value}</span>;
  return <time dateTime={value}>{(precise ? preciseFormat : format).format(date)} UTC</time>;
}
