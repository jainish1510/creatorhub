import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useHistory } from "@/lib/history";
import * as T from "@/lib/timeline";
import type { Asset } from "@/lib/types";

export type Sel = { kind: "v" | "s" | "c" | "m"; id: number } | null;
const KEY = "ch.studio.v1";
const ref = (a: Asset): T.AssetRef => ({ id: a.id, name: a.name, duration: a.duration ?? 0, width: a.width, height: a.height });

function restore(): { doc: T.Doc; transcripts: Record<number, T.Transcript[]> } {
  try { const j = JSON.parse(sessionStorage.getItem(KEY) || "null"); if (j?.doc?.v) return { doc: { ...T.emptyDoc(), ...j.doc }, transcripts: j.transcripts ?? {} }; } catch { /* ignore */ }
  return { doc: T.emptyDoc(), transcripts: {} };
}

/** Everything the Clip Studio edits: the timeline document (with undo/redo), selection, and cached transcripts. */
export function useStudio() {
  const init = useRef(restore());
  const hist = useHistory<T.Doc>(init.current.doc);
  const doc = hist.state; const set = hist.set;
  const [sel, setSel] = useState<Sel>(null);
  const [transcripts, setTranscripts] = useState<Record<number, T.Transcript[]>>(init.current.transcripts);
  useEffect(() => { const t = setTimeout(() => { try { sessionStorage.setItem(KEY, JSON.stringify({ doc, transcripts })); } catch { /* quota: not critical */ } }, 400); return () => clearTimeout(t); }, [doc, transcripts]);
  useEffect(() => { if (sel && !exists(doc, sel)) setSel(null); }, [doc, sel]);

  const addVideo = useCallback((a: Asset, start = 0, end?: number) => { const c = T.newV(ref(a), start, end ?? a.duration ?? 0); set((d) => ({ ...d, v: [...d.v, c] })); setSel({ kind: "v", id: c.id }); return c; }, [set]);
  const addRanges = useCallback((a: Asset, ranges: { start: number; end: number; title?: string }[]) => {
    set((d) => {
      let t = T.total(d); const v = [...d.v]; const markers = [...d.markers];
      for (const r of ranges) { const c = T.newV(ref(a), r.start, r.end); v.push(c); if (r.title) markers.push({ id: T.nid(), t: Math.round(t * 1000) / 1000, label: r.title.slice(0, 80) }); t += T.vDur(c); }
      return { ...d, v, markers };
    });
  }, [set]);
  const addSound = useCallback((a: Asset, at: number, lane: 0 | 1) => { const c = T.newS(ref(a), at, lane); set((d) => ({ ...d, s: [...d.s, c] })); setSel({ kind: "s", id: c.id }); }, [set]);
  const addMarker = useCallback((t: number, label = "") => { const m = { id: T.nid(), t: Math.round(t * 100) / 100, label }; set((d) => ({ ...d, markers: [...d.markers, m] })); setSel({ kind: "m", id: m.id }); }, [set]);
  const addCue = useCallback((t: number) => { const c = { id: T.nid(), start: t, end: t + 2, text: "New caption" }; set((d) => ({ ...d, cues: [...d.cues, c] })); setSel({ kind: "c", id: c.id }); }, [set]);
  const remove = useCallback((s: Sel) => {
    if (!s) return;
    set((d) => s.kind === "v" ? T.removeV(d, s.id) : s.kind === "s" ? { ...d, s: d.s.filter((x) => x.id !== s.id) } : s.kind === "c" ? { ...d, cues: d.cues.filter((x) => x.id !== s.id) } : { ...d, markers: d.markers.filter((x) => x.id !== s.id) });
    setSel(null);
  }, [set]);
  /** Splits the selected sound, else the picture, at the playhead. */
  const split = useCallback((t: number): boolean => {
    const cur = hist.state;
    if (sel?.kind === "s") { const r = T.splitS(cur, sel.id, t); if (r.newId) { set(r.doc); setSel({ kind: "s", id: r.newId }); return true; } return false; }
    const r = T.splitV(cur, t); if (r.newId) { set(r.doc); setSel({ kind: "v", id: r.newId }); return true; } return false;
  }, [hist.state, sel, set]);
  const clear = useCallback(() => { hist.set(T.emptyDoc()); setSel(null); setTranscripts({}); }, [hist]);
  const selected = useMemo(() => find(doc, sel), [doc, sel]);
  return { doc, set, sel, setSel, selected, transcripts, setTranscripts, addVideo, addRanges, addSound, addMarker, addCue, remove, split, clear, undo: hist.undo, redo: hist.redo, canUndo: hist.canUndo, canRedo: hist.canRedo };
}
export type Studio = ReturnType<typeof useStudio>;

function exists(d: T.Doc, s: NonNullable<Sel>) { return s.kind === "v" ? d.v.some((x) => x.id === s.id) : s.kind === "s" ? d.s.some((x) => x.id === s.id) : s.kind === "c" ? d.cues.some((x) => x.id === s.id) : d.markers.some((x) => x.id === s.id); }
function find(d: T.Doc, s: Sel) {
  if (!s) return null;
  return s.kind === "v" ? ((d.v.find((x) => x.id === s.id) ?? null) as T.VClip | null) : s.kind === "s" ? (d.s.find((x) => x.id === s.id) ?? null) : s.kind === "c" ? (d.cues.find((x) => x.id === s.id) ?? null) : (d.markers.find((x) => x.id === s.id) ?? null);
}

/** Runs a job and resolves with its result; used to transcribe several files in a row. */
export async function runJob<R = any>(path: string, body: unknown, onProgress?: (p: number, stage: string) => void, signal?: { cancelled: boolean }): Promise<R> {
  const { job_id } = await api.post<{ job_id: number }>(path, body);
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    if (signal?.cancelled) { await api.post(`/jobs/${job_id}/cancel`).catch(() => {}); throw new Error("Cancelled"); }
    const j = await api.get<any>(`/jobs/${job_id}`);
    onProgress?.(j.progress ?? 0, j.stage ?? "");
    if (j.status === "succeeded") return j.result as R;
    if (["failed", "cancelled", "interrupted"].includes(j.status)) throw Object.assign(new Error(j.error || `Job ${j.status}`), { code: j.result?.code });
  }
}
