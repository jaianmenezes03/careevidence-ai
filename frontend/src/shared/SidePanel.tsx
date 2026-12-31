import { type ReactNode, type RefObject, useId } from "react";

import { Drawer } from "./ui/Drawer";
import { useMediaQuery } from "./useMediaQuery";

interface SidePanelProps {
  title: string;
  /** Said by the drawer. */
  description: string;
  /** Shown on a wide screen while nothing is chosen. */
  emptyText: string;
  /** Undefined when nothing is chosen. */
  children: ReactNode;
  onClose: () => void;
  /** The button that opened it, which gets the focus back. */
  opener: RefObject<HTMLElement | null>;
}

/** Beside a list on a wide screen, and in a drawer on a narrow one. */
export function SidePanel(props: SidePanelProps) {
  const { title, description, emptyText, children, onClose, opener } = props;
  const id = useId();
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");
  if (sideBySide) {
    return (
      <section aria-labelledby={id} className="min-w-0 border-l border-line pl-6">
        <div className="sticky top-6">
          <h2 id={id} className="mb-3">
            {title}
          </h2>
          {children ?? <p className="text-secondary">{emptyText}</p>}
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
      title={title}
      description={description}
    >
      {children}
    </Drawer>
  );
}
