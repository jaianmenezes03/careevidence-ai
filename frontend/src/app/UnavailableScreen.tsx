import { ScreenMessage } from "./ScreenMessage";
import type { Screen } from "./screens";

/** A screen whose data the API does not provide yet. */
export function UnavailableScreen({ title, unavailable }: Screen) {
  return (
    <ScreenMessage title={title} status="Not available in this profile">
      <p>{unavailable}</p>
    </ScreenMessage>
  );
}
