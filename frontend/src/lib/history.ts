import { useCallback, useRef, useState } from "react";

/** State with undo/redo. Changes made within `mergeMs` of each other form one undo step (so dragging a slider is one step). */
export function useHistory<T>(initial: T, mergeMs = 450) {
  const [s, setS] = useState({ past: [] as T[], present: initial, future: [] as T[] });
  const last = useRef(0);
  const set = useCallback((v: T | ((p: T) => T)) => setS((h) => {
    const next = typeof v === "function" ? (v as (p: T) => T)(h.present) : v;
    if (next === h.present) return h;
    const now = Date.now(); const merge = now - last.current < mergeMs && h.past.length > 0; last.current = now;
    return { past: merge ? h.past : [...h.past.slice(-99), h.present], present: next, future: [] };
  }), [mergeMs]);
  const undo = useCallback(() => { last.current = 0; setS((h) => (h.past.length ? { past: h.past.slice(0, -1), present: h.past[h.past.length - 1], future: [h.present, ...h.future] } : h)); }, []);
  const redo = useCallback(() => { last.current = 0; setS((h) => (h.future.length ? { past: [...h.past, h.present], present: h.future[0], future: h.future.slice(1) } : h)); }, []);
  const reset = useCallback((v: T) => { last.current = 0; setS({ past: [], present: v, future: [] }); }, []);
  return { state: s.present, set, undo, redo, reset, canUndo: s.past.length > 0, canRedo: s.future.length > 0 };
}
