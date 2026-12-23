import React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/cn";

/**
 * The one button. ``ui`` marks an element of the interface: such a link has no underline (see globals.css).
 * Links that look like buttons use ``buttonClass`` on a <Link> instead of a nested button.
 */
export const buttonClass = cva(
  "ui inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md border font-medium transition-colors " +
    "disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0 cursor-pointer no-underline",
  {
    variants: {
      variant: {
        primary: "border-transparent bg-accent-solid text-white hover:bg-accent-solid-hover",
        secondary: "border-line bg-surface text-fg hover:border-line-strong hover:bg-surface-2",
        ghost: "border-transparent bg-transparent text-fg-muted hover:bg-surface-2 hover:text-fg",
        outline: "border-line bg-transparent text-fg-muted hover:border-line-strong hover:text-fg",
      },
      size: {
        xs: "h-7 px-2 text-xs",
        sm: "h-8 px-3 text-sm",
        md: "h-9 px-3.5 text-sm",
        lg: "h-10 px-4 text-sm",
        icon: "size-8 p-0",
      },
    },
    defaultVariants: { variant: "secondary", size: "sm" },
  },
);

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonClass>;

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn(buttonClass({ variant, size }), className)} {...props} />;
}
