import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
export const buttonVariants = cva("btn", {
  variants: {
    variant: { default: "solid", outline: "outlineButton", ghost: "ghost" },
    size: { default: "normal", icon: "icon" },
  },
  defaultVariants: { variant: "default", size: "default" },
});
export function Button({
  variant,
  size,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants>) {
  return (
    <button
      className={buttonVariants({ variant, size, className })}
      {...props}
    />
  );
}
