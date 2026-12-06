import { cn } from "../../lib/utils";

/** Supplied RecoverAI brand mark (assests/favicon.jpeg -> public/brand/recoverai-mark.jpeg). Corners are clipped. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span className={cn("block shrink-0 overflow-hidden rounded-[10px] bg-sidebar", className)}>
      <img src="/brand/recoverai-mark.jpeg" alt="" aria-hidden="true" className="size-full scale-[1.16] object-cover" />
    </span>
  );
}

/** Mark + wordmark for dark surfaces (navy sidebar). Colours follow the supplied logo. */
export function SidebarBrand({ collapsed = false }: { collapsed?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <BrandMark className="size-8" />
      <span className={cn("text-[17px] font-bold tracking-tight text-white", collapsed && "lg:sr-only")}>
        Recover<span className="text-[#2ec5c0]">AI</span>
      </span>
    </span>
  );
}

/** Full supplied wordmark (assests/logo.jpeg) for light surfaces; multiply blends its light backdrop away. */
export function BrandWordmark({ className }: { className?: string }) {
  return <img src="/brand/recoverai-logo.jpeg" alt="RecoverAI" className={cn("h-8 w-auto mix-blend-multiply", className)} />;
}
