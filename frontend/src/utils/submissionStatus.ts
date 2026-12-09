import type { DocumentStatus } from "@/types/api";

/* A submission's status is its document's status in the processing pipeline. */
export type SubmissionStatus = DocumentStatus;

export const SUBMISSION_STATUS_LABEL: Record<SubmissionStatus, string> = {
  queued: "Queued",
  processed: "Checking similarity",
  complete: "Complete",
  failed: "Failed",
};

/** Still moving through the pipeline: the worker has more to do. */
export const isInProgress = (status: SubmissionStatus) => status === "queued" || status === "processed";

/** The document preview is ready, so the submission can be opened. */
export const canOpen = (status: SubmissionStatus) => status === "processed" || status === "complete";

/** How often lists refetch while something is still in progress. */
const POLL_INTERVAL = 3000;

/** A refetchInterval that polls until none of the statuses is in progress. */
export const pollWhileInProgress = (statuses: SubmissionStatus[] | undefined) =>
  statuses?.some(isInProgress) ? POLL_INTERVAL : false;
