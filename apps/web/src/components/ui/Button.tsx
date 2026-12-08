import React from "react";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

const VARIANT_CLASSES: Record<Variant, string> = {
  primary: "bg-accent-solid text-white hover:bg-accent-solid-hover border-transparent",
  secondary: "bg-surface text-text border-border hover:bg-surface-subtle",
  ghost:
    "bg-transparent text-text-secondary border-transparent hover:bg-surface-subtle hover:text-text",
  danger: "bg-danger-bg text-danger border-danger/30 hover:opacity-90",
};

const SIZE_CLASSES: Record<Size, string> = {
  sm: "min-h-[44px] lg:min-h-[32px] [@media(pointer:coarse)]:min-h-[44px] px-3 text-[13px]",
  md: "min-h-[44px] lg:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] px-3.5 text-[14px]",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

export function Button({
  variant = "secondary",
  size = "md",
  className,
  type = "button",
  disabled,
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-control border font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50",
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        className
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
