import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import type { Job } from "./types";
import { useApp } from "@/stores/app";

export const FINAL = ["succeeded", "failed", "cancelled", "interrupted"];

/** Poll a job (the WebSocket adds streamed tokens on top). */
export function useJob(jobId: number | null | undefined) {
  const q = useQuery({ queryKey: ["job", jobId], queryFn: () => api.get<Job>(`/jobs/${jobId}`), enabled: !!jobId, refetchInterval: (query) => (query.state.data && FINAL.includes(query.state.data.status) ? false : 800) });
  const live = useApp((s) => (jobId ? s.jobEvents[jobId] : undefined));
  const job = q.data;
  const progress = job && FINAL.includes(job.status) ? job.progress : Math.max(job?.progress ?? 0, live?.progress ?? 0);
  return { job, progress, stage: live?.stage || job?.stage || "", running: !!jobId && !!job && !FINAL.includes(job.status), done: job?.status === "succeeded", failed: job?.status === "failed", cancelled: job?.status === "cancelled", result: job?.result ?? {}, error: job?.error ?? "", code: (job?.result as any)?.code as string | undefined, details: (job?.result as any)?.details };
}

/** Start a job via any POST that returns {job_id}. */
export function useStartJob(path: string) {
  const [jobId, setJobId] = useState<number | null>(null);
  const toast = useApp((s) => s.toast);
  const m = useMutation({ mutationFn: (body: any) => api.post<{ job_id: number }>(path, body), onSuccess: (r) => setJobId(r.job_id), onError: (e: ApiError) => toast(e.message, "bad") });
  const job = useJob(jobId);
  return { start: (b: any) => { setJobId(null); return m.mutateAsync(b); }, starting: m.isPending, jobId, reset: () => setJobId(null), ...job };
}

export function useToastError() {
  const toast = useApp((s) => s.toast);
  return (e: unknown) => toast(e instanceof Error ? e.message : String(e), "bad");
}

export function useDebounced<T>(v: T, ms = 300) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

export const useProjects = () => useQuery({ queryKey: ["projects"], queryFn: () => api.get<any[]>("/projects") });
export const useBrandKits = () => useQuery({ queryKey: ["brand"], queryFn: () => api.get<any[]>("/brand") });
export const useInvalidate = () => { const qc = useQueryClient(); return (...k: string[]) => k.forEach((x) => qc.invalidateQueries({ queryKey: [x] })); };
