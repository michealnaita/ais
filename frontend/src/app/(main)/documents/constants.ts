import type { FilterOption } from "@/types/filter";
import type { DocumentFilter } from "./types";

export const FILTERS: FilterOption<DocumentFilter>[] = [
  { key: "all", label: "All" },
  { key: "queued", label: "Queued" },
  { key: "processed", label: "Checking similarity" },
  { key: "complete", label: "Complete" },
  { key: "failed", label: "Failed" },
];
