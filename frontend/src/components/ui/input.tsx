import * as React from "react";

import { cn } from "@/lib/utils";

export const fieldClass =
  "w-full rounded-md border border-line-strong bg-bg px-3 text-[13px] text-fg shadow-[0_1px_2px_rgb(24_24_27/0.04)] transition-colors placeholder:text-faint hover:border-faint focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/15 disabled:opacity-60";

export function Input({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(fieldClass, "h-9", className)} {...props} />;
}
