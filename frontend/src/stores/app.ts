import { create } from "zustand";

type Toast = { id: number; text: string; tone: "info" | "good" | "bad" };
type S = {
  collapsed: boolean; theme: "dark"; paletteOpen: boolean; onboardingOpen: boolean; shortcutsOpen: boolean; queueOpen: boolean; toasts: Toast[];
  system: { cpu_percent?: number; ram_used_mb?: number; ram_total_mb?: number; vram_used_mb?: number | null; vram_total_mb?: number | null; gpu_name?: string | null; loaded?: string | null };
  jobEvents: Record<number, { progress?: number; stage?: string; status?: string; error?: string; code?: string | null; result?: any }>;
  tokens: Record<number, Record<number, string>>; items: Record<number, string[]>;
  toggleSidebar: () => void; setTheme: (t: "dark") => void; setPalette: (b: boolean) => void; setOnboarding: (b: boolean) => void; setShortcuts: (b: boolean) => void; setQueue: (b: boolean) => void;
  toast: (text: string, tone?: Toast["tone"]) => void; dismiss: (id: number) => void;
};
const saved = (k: string, d: string) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
let tid = 1;
export const useApp = create<S>((set, get) => ({
  collapsed: saved("ch.collapsed", "0") === "1", theme: "dark", paletteOpen: false, onboardingOpen: false, shortcutsOpen: false, queueOpen: false, toasts: [],
  system: {}, jobEvents: {}, tokens: {}, items: {},
  toggleSidebar: () => { const c = !get().collapsed; localStorage.setItem("ch.collapsed", c ? "1" : "0"); set({ collapsed: c }); },
  setTheme: () => {},
  setPalette: (b) => set({ paletteOpen: b }), setOnboarding: (b) => set({ onboardingOpen: b }), setShortcuts: (b) => set({ shortcutsOpen: b }), setQueue: (b) => set({ queueOpen: b }),
  toast: (text, tone = "info") => { const id = tid++; set((s) => ({ toasts: [...s.toasts, { id, text, tone }] })); setTimeout(() => get().dismiss(id), tone === "bad" ? 8000 : 4000); },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
