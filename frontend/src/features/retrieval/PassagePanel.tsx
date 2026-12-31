import { type ReactNode, type RefObject } from "react";

import { Drawer } from "../../shared/ui/Drawer";
import { useMediaQuery } from "../../shared/useMediaQuery";

interface PassagePanelProps {
  /** Undefined when no passage was chosen. */
  children: ReactNode;
  onClose: () => void;
  /** The button that opened it, which gets the focus back. */
  opener: RefObject<HTMLElement | null>;
}

/** Beside the lists on a wide screen, and in a drawer on a narrow one. */
export function PassagePanel({ children, onClose, opener }: PassagePanelProps) {
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");
  if (sideBySide) {
    return (
      <section aria-labelledby="passage" className="min-w-0 border-l border-line pl-6">
        <div className="sticky top-6">
          <h2 id="passage" className="mb-3">
            Passage
          </h2>
          {children ?? <p className="text-secondary">Choose a passage to see its stages.</p>}
        </div>
      </section>
    );
  }
  return (
    <Drawer
      open={Boolean(children)}
      onOpenChange={onClose}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        // Opened from a link, there is no button to go back to.
        (opener.current ?? document.getElementById("main"))?.focus();
      }}
      title="Passage"
      description="What each stage did with it."
    >
      {children}
    </Drawer>
  );
}
