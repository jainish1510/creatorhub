import { create } from "zustand";

type Toast = { id: number; text: string; tone: "info" | "good" | "bad" };
type S = {
  collapsed: boolean; theme: "light" | "dark"; paletteOpen: boolean; queueOpen: boolean; toasts: Toast[];
  system: { cpu_percent?: number; ram_used_mb?: number; ram_total_mb?: number; vram_used_mb?: number | null; vram_total_mb?: number | null; gpu_name?: string | null; loaded?: string | null };
  jobEvents: Record<number, { progress?: number; stage?: string; status?: string; error?: string; code?: string | null; result?: any }>;
  tokens: Record<number, Record<number, string>>; items: Record<number, string[]>;
  toggleSidebar: () => void; setTheme: (t: "light" | "dark") => void; setPalette: (b: boolean) => void; setQueue: (b: boolean) => void;
  toast: (text: string, tone?: Toast["tone"]) => void; dismiss: (id: number) => void;
};
const saved = (k: string, d: string) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
let tid = 1;
export const useApp = create<S>((set, get) => ({
  collapsed: saved("ch.collapsed", "0") === "1", theme: (saved("ch.theme", matchMedia?.("(prefers-color-scheme: dark)")?.matches ? "dark" : "light") as any), paletteOpen: false, queueOpen: false, toasts: [],
  system: {}, jobEvents: {}, tokens: {}, items: {},
  toggleSidebar: () => { const c = !get().collapsed; localStorage.setItem("ch.collapsed", c ? "1" : "0"); set({ collapsed: c }); },
  setTheme: (t) => { localStorage.setItem("ch.theme", t); document.documentElement.dataset.theme = t; set({ theme: t }); },
  setPalette: (b) => set({ paletteOpen: b }), setQueue: (b) => set({ queueOpen: b }),
  toast: (text, tone = "info") => { const id = tid++; set((s) => ({ toasts: [...s.toasts, { id, text, tone }] })); setTimeout(() => get().dismiss(id), tone === "bad" ? 8000 : 4000); },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
