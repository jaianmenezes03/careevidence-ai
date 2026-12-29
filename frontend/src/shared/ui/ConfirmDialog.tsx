import { AlertDialog } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";

import { Button } from "./Button";

interface ConfirmDialogProps extends Required<
  Pick<ComponentProps<typeof AlertDialog.Content>, "onCloseAutoFocus">
> {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  closeLabel: string;
  children: ReactNode;
  /** The button that confirms. It does not close the dialog by itself. */
  action: ReactNode;
  onOpenAutoFocus?: (event: Event) => void;
}

/** Asks before an action. It opens with the focus on the button that changes nothing. */
export function ConfirmDialog({
  open,
  onClose,
  title,
  description,
  closeLabel,
  children,
  action,
  onOpenAutoFocus,
  onCloseAutoFocus,
}: ConfirmDialogProps) {
  return (
    <AlertDialog.Root open={open} onOpenChange={onClose}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 bg-ink/30" />
        <AlertDialog.Content
          {...(onOpenAutoFocus && { onOpenAutoFocus })}
          onCloseAutoFocus={onCloseAutoFocus}
          className="fixed top-1/2 left-1/2 flex max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-[480px] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 overflow-y-auto rounded-md border border-line bg-surface p-5 shadow-xl"
        >
          <div>
            <AlertDialog.Title>{title}</AlertDialog.Title>
            <AlertDialog.Description className="mt-1 text-secondary">
              {description}
            </AlertDialog.Description>
          </div>
          {children}
          <div className="flex flex-wrap justify-end gap-3">
            <AlertDialog.Cancel asChild>
              <Button>{closeLabel}</Button>
            </AlertDialog.Cancel>
            {action}
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
