"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, isApiError } from "@/lib/api";
import { queryKeys } from "@/lib/queryKeys";
import type { SubmissionResponse } from "@/types/api";
import { saveBlob } from "./utils";

/** Instructor re-scores a submission's report with a new passage threshold. */
export function useRegenerateReport(submissionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (similarityThreshold: number) =>
      api.patch<SubmissionResponse>(`/submissions/${submissionId}/similarity-threshold`, { similarityThreshold }).then(r => r.data),
    /* exact: the document HTML doesn't change, so leave its query alone. */
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.submissions.detail(submissionId), exact: true }),
      queryClient.invalidateQueries({ queryKey: ["submissions", "list"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.dashboard }),
    ]),
  });
}

/** Download the submitted file as it was uploaded. The backend allows its author, the
    assignment's instructor and admins. Fetched as a blob (not a plain link) so the auth
    cookie and error handling work like every other API call. */
export function useDownloadDocument() {
  return useMutation({
    mutationFn: ({ documentId }: { documentId: string; fileName: string }) =>
      api.get<Blob>(`/documents/${documentId}/download`, { responseType: "blob" }).then(r => r.data),
    onSuccess: (blob, { fileName }) => saveBlob(blob, fileName),
    /* With responseType "blob" the error body isn't parsed, so word the message by status. */
    onError: error => toast.error(
      isApiError(error, 403) ? "You don't have access to this file."
        : isApiError(error, 404) ? "This file is no longer available."
        : "Couldn't download the file. Try again.",
    ),
  });
}
