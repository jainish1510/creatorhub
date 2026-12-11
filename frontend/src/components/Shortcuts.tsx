import React, { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Kbd, Modal } from "@/components/ui";
import { useApp } from "@/stores/app";

export const GO: Record<string, [string, string]> = { d: ["/", "Dashboard"], c: ["/create", "Create"], v: ["/video", "Video Studio"], i: ["/image", "Image Studio"], t: ["/thumbnail", "Thumbnail Studio"], a: ["/audio", "Audio Studio"], p: ["/planner", "Planner"], l: ["/library", "Library"], m: ["/models", "Model Center"], s: ["/settings", "Settings"] };
const EDITOR: [string, string][] = [["Space", "Play / pause"], ["J / L", "Back / forward 5 seconds"], ["← / →", "Step 1 frame (hold Shift: 1 second)"], ["I / O", "Set start / end of the selected piece"], ["S", "Split at playhead"], ["Delete", "Remove the selected piece"], ["Ctrl Z / Ctrl Shift Z", "Undo / redo"]];
const THUMB: [string, string][] = [["Arrow keys", "Nudge the selected layer 1 px (Shift: 10 px)"], ["Delete", "Remove the selected layer"], ["Ctrl Z / Ctrl Shift Z", "Undo / redo"]];

export const isTyping = (t: EventTarget | null) => !!(t as HTMLElement | null)?.closest?.("input,textarea,select,[contenteditable=true]");

/** Global shortcuts: "?" help, "g" then a letter to go to a page, Ctrl K is handled by the palette. */
export function useGlobalShortcuts() {
  const nav = useNavigate(); const setShortcuts = useApp((s) => s.setShortcuts);
  useEffect(() => {
    let g = 0;
    const h = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "?") { e.preventDefault(); setShortcuts(true); return; }
      if (g && Date.now() - g < 1200 && GO[e.key.toLowerCase()]) { e.preventDefault(); nav(GO[e.key.toLowerCase()][0]); g = 0; return; }
      g = e.key === "g" ? Date.now() : 0;
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [nav, setShortcuts]);
}

export default function Shortcuts() {
  const open = useApp((s) => s.shortcutsOpen); const set = useApp((s) => s.setShortcuts);
  const Row = ({ k, d }: { k: string; d: string }) => <div className="flex items-center justify-between py-1.5 text-[13px]"><span className="text-muted">{d}</span><span className="flex gap-1">{k.split(" / ").map((x) => <Kbd key={x}>{x}</Kbd>)}</span></div>;
  return <Modal open={open} onClose={() => set(false)} wide title="Keyboard shortcuts"><div className="grid gap-6 md:grid-cols-2">
    <div><h3 className="mb-1 text-[12px] font-semibold uppercase tracking-wide text-faint">Everywhere</h3><Row k="Ctrl K" d="Search pages and tools" /><Row k="?" d="Show this list" /><Row k="Esc" d="Close a dialog" />{Object.entries(GO).map(([k, [, label]]) => <Row key={k} k={`G then ${k.toUpperCase()}`} d={`Go to ${label}`} />)}</div>
    <div className="space-y-5"><div><h3 className="mb-1 text-[12px] font-semibold uppercase tracking-wide text-faint">Video editor</h3>{EDITOR.map(([k, d]) => <Row key={k} k={k} d={d} />)}</div><div><h3 className="mb-1 text-[12px] font-semibold uppercase tracking-wide text-faint">Thumbnail editor</h3>{THUMB.map(([k, d]) => <Row key={k} k={k} d={d} />)}</div></div></div></Modal>;
}
