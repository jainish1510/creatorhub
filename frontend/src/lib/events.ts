import { QueryClient } from "@tanstack/react-query";
import { useApp } from "@/stores/app";
import { wsUrl } from "./api";

/** One WebSocket for live job progress, streamed tokens and hardware stats. Reconnects automatically. */
export function connectEvents(qc: QueryClient) {
  let ws: WebSocket | null = null, stopped = false, retry = 500;
  const open = () => {
    ws = new WebSocket(wsUrl());
    ws.onopen = () => { retry = 500; };
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data);
      const set = useApp.setState;
      if (e.type === "system") set({ system: e });
      else if (e.type === "job.progress") set((s) => ({ jobEvents: { ...s.jobEvents, [e.job_id]: { ...s.jobEvents[e.job_id], progress: e.progress, stage: e.stage } } }));
      else if (e.type === "job.status") {
        set((s) => ({ jobEvents: { ...s.jobEvents, [e.job_id]: { ...s.jobEvents[e.job_id], status: e.status, error: e.error, code: e.code, result: e.result } } }));
        qc.invalidateQueries({ queryKey: ["jobs"] });
        if (["succeeded", "failed", "cancelled"].includes(e.status)) qc.invalidateQueries();
      } else if (e.type === "job.created") qc.invalidateQueries({ queryKey: ["jobs"] });
      else if (e.type === "token") set((s) => ({ tokens: { ...s.tokens, [e.job_id]: { ...s.tokens[e.job_id], [e.variant]: (s.tokens[e.job_id]?.[e.variant] ?? "") + e.text } } }));
      else if (e.type === "item") set((s) => ({ items: { ...s.items, [e.job_id]: [...(s.items[e.job_id] ?? []), e.text] } }));
    };
    ws.onclose = () => { if (!stopped) setTimeout(open, (retry = Math.min(retry * 2, 8000))); };
  };
  open();
  return () => { stopped = true; ws?.close(); };
}
