import * as React from "react";

import { cn } from "@/lib/utils";

export function Badge({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-[5px] border border-line px-1.5 py-px text-[11.5px] font-medium leading-[18px] text-muted",
        className,
      )}
      {...props}
    />
  );
}
