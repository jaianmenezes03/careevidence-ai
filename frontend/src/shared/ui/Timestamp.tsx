const format = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

/** Always UTC, so two reviewers never read different times for the same record. */
export function Timestamp({ value }: { value: string }) {
  const date = new Date(value);
  // An unreadable value is shown as received, never guessed.
  if (Number.isNaN(date.getTime())) return <span>{value}</span>;
  return <time dateTime={value}>{format.format(date)} UTC</time>;
}
