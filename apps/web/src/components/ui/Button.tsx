import React from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

const VARIANT_CLASSES: Record<Variant, string> = {
  primary:
    "bg-accent-solid text-white hover:bg-accent-solid-hover border-transparent shadow-[inset_0_1px_0_rgba(255,255,255,0.22),var(--shadow-1)]",
  secondary: "bg-surface text-text border-border shadow-elev-1 hover:bg-surface-subtle",
  ghost:
    "bg-transparent text-text-secondary border-transparent hover:bg-surface-subtle hover:text-text",
  danger: "bg-danger-bg text-danger border-danger/30 shadow-elev-1 hover:opacity-90",
};

const SIZE_CLASSES: Record<Size, string> = {
  sm: "min-h-[44px] lg:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] px-3.5 text-[13px]",
  md: "min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] px-4 text-[14px]",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
}

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  className,
  type = "button",
  disabled,
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-control border font-medium transition-[background-color,border-color,color,box-shadow,transform] duration-[var(--motion-fast)] ease-[var(--motion-ease)] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100",
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        variant === "primary" && size === "md" ? "lg:min-h-[44px]" : "",
        className
      )}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}
