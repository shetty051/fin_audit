import React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 rounded-md text-xs font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090d14] disabled:pointer-events-none disabled:opacity-45 cursor-pointer",
  {
    variants: {
      variant: {
        primary: "bg-sky-500 text-slate-950 hover:bg-sky-400 shadow-sm",
        secondary: "bg-[#161f30] text-slate-100 border border-[#2a364d] hover:bg-[#1d283d]",
        outline: "border border-[#2a364d] bg-transparent text-slate-200 hover:bg-[#161f30]",
        ghost: "bg-transparent text-slate-300 hover:bg-[#161f30] hover:text-slate-100",
        danger: "bg-rose-500/90 text-white hover:bg-rose-500",
        success: "bg-emerald-500/90 text-slate-950 hover:bg-emerald-400",
      },
      size: {
        sm: "h-7 px-2.5 text-xs",
        md: "h-8 px-3 text-xs",
        lg: "h-9 px-4 text-sm",
      },
    },
    defaultVariants: {
      variant: "primary",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return (
    <button type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />
  );
}
