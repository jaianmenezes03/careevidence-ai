import type { ComponentProps } from "react";

import { SidePanel } from "../../shared/SidePanel";

type PassagePanelProps = Pick<ComponentProps<typeof SidePanel>, "children" | "onClose" | "opener">;

export function PassagePanel(props: PassagePanelProps) {
  return (
    <SidePanel
      {...props}
      title="Passage"
      description="What each stage did with it."
      emptyText="Choose a passage to see its stages."
    />
  );
}
