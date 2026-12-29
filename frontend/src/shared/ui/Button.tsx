import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "./cn";

const button = cva(
  "inline-flex min-h-9 items-center justify-center gap-2 rounded-sm border px-4 font-medium transition-[background-color,border-color] duration-[120ms] pointer-coarse:min-h-11 pointer-coarse:min-w-11 disabled:cursor-not-allowed disabled:border-line disabled:bg-surface-subtle disabled:text-secondary aria-disabled:cursor-not-allowed aria-disabled:border-line aria-disabled:bg-surface-subtle aria-disabled:text-secondary",
  {
    variants: {
      variant: {
        primary: "border-forest bg-forest text-surface hover:border-ink hover:bg-ink",
        secondary: "border-control bg-surface text-text hover:bg-sage",
        ghost: "border-transparent text-ink hover:bg-sage",
      },
    },
    defaultVariants: { variant: "secondary" },
  },
);

type ButtonProps = ComponentProps<"button"> & VariantProps<typeof button>;

export function Button({ variant, className, type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn(button({ variant }), className)} {...props} />;
}
