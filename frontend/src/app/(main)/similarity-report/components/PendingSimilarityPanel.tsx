import { FLOATING_CARD } from "@/components/layout/FramelessPage";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/utils/cn";
import { CARD_HEADER } from "../constants";

/* Takes the matched sources panel's place while the document is "processed": the
   preview is ready but the similarity check is still running. Same frame and header
   as the real panel, so the report doesn't jump when the results arrive. */
export function PendingSimilarityPanel() {
  return (
    <aside aria-live="polite" className={cn(FLOATING_CARD, "flex w-[432px] shrink-0 flex-col overflow-hidden max-[1200px]:w-[360px]")}>
      <div className={cn(CARD_HEADER, "gap-3 px-4")}>
        {/* An empty score ring with a spinner where the percentage will be. */}
        <div className="flex size-14 shrink-0 items-center justify-center rounded-full bg-[#ededed]">
          <div className="flex size-[46px] items-center justify-center rounded-full bg-white">
            <Spinner className="size-5 text-ink-tertiary" />
          </div>
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] tracking-[.06em] text-ink-tertiary uppercase">Overall similarity</div>
          <div className="mt-0.5 truncate text-[15px] font-semibold text-ink-tertiary">Waiting for similarity check</div>
        </div>
      </div>
      <div className="flex flex-1 items-center justify-center px-4">
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Similarity check in progress</EmptyTitle>
            <EmptyDescription>
              The document is ready to read, but it&apos;s still being compared against other submissions.
              The score and matched sources appear here as soon as the check is complete. There&apos;s no need to refresh.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      </div>
    </aside>
  );
}
