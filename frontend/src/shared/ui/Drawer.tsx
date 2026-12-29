import { XIcon } from "@phosphor-icons/react";
import { Dialog } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";

import { Button } from "./Button";

interface DrawerProps
  extends
    Pick<ComponentProps<typeof Dialog.Root>, "open" | "onOpenChange">,
    Pick<ComponentProps<typeof Dialog.Content>, "onCloseAutoFocus"> {
  /**
   * The control that opens the drawer; focus returns to it on close by default.
   * Without one, control "open" and place the focus in "onCloseAutoFocus".
   */
  trigger?: ReactNode;
  title: string;
  description: string;
  children: ReactNode;
}

export function Drawer({
  trigger,
  title,
  description,
  children,
  onCloseAutoFocus,
  ...root
}: DrawerProps) {
  return (
    <Dialog.Root {...root}>
      {trigger && <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-ink/30" />
        <Dialog.Content
          {...(onCloseAutoFocus && { onCloseAutoFocus })}
          className="fixed inset-y-0 right-0 flex w-full max-w-[420px] animate-drawer-in flex-col gap-4 overflow-y-auto border-l border-line bg-surface p-5 shadow-xl"
        >
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <Dialog.Title>{title}</Dialog.Title>
              <Dialog.Description className="break-words text-secondary">
                {description}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" aria-label="Close" className="px-2">
                <XIcon aria-hidden size={18} />
              </Button>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
