"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/queryKeys";
import { pollWhileInProgress } from "@/utils/submissionStatus";
import type { RepositoryDocument } from "./types";

/* Poll until every document is complete or failed, so rows update on their own. */
const pollWhileProcessing = ({ state }: { state: { data?: RepositoryDocument[] } }) =>
  pollWhileInProgress(state.data?.map(d => d.status));

/** Every document in the repository, newest first (admin only). */
export function useDocuments() {
  return useQuery({
    queryKey: queryKeys.documents,
    queryFn: () => api.get<RepositoryDocument[]>("/documents/").then(r =>
      [...r.data].sort((a, b) => b.uploadedAt.localeCompare(a.uploadedAt))),
    refetchInterval: pollWhileProcessing,
  });
}
