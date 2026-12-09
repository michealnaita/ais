import type { FilterOption } from "@/types/filter";
import type { SubmissionFilter } from "@/types/submission";

export const FILTERS: FilterOption<SubmissionFilter>[] = [
  { key: "all", label: "All" },
  { key: "queued", label: "Queued" },
  { key: "processed", label: "Checking similarity" },
  { key: "complete", label: "Complete" },
  { key: "failed", label: "Failed" },
];
