import { Tabs as TabsPrimitive } from "radix-ui";
import type { ComponentProps } from "react";

import { cn } from "./cn";

export const Tabs = TabsPrimitive.Root;

export function TabsList({
  label,
  className,
  ...props
}: ComponentProps<typeof TabsPrimitive.List> & { label: string }) {
  return (
    <TabsPrimitive.List
      aria-label={label}
      className={cn("flex gap-1 overflow-x-auto border-b border-line", className)}
      {...props}
    />
  );
}

export function TabsTrigger({ className, ...props }: ComponentProps<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "min-h-10 shrink-0 border-b-2 border-transparent px-3 text-secondary -outline-offset-2 hover:text-ink data-[state=active]:border-forest data-[state=active]:font-semibold data-[state=active]:text-ink pointer-coarse:min-h-11",
        className,
      )}
      {...props}
    />
  );
}

export function TabsContent({ className, ...props }: ComponentProps<typeof TabsPrimitive.Content>) {
  return <TabsPrimitive.Content className={cn("pt-4", className)} {...props} />;
}
