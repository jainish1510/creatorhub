import Onboarding from "./Onboarding";
import Shortcuts, { useGlobalShortcuts } from "./Shortcuts";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AudioLines, Bot, Brain, CalendarDays, ChevronsLeft, Clapperboard, Command, FolderKanban, Image as ImageIcon, Layers, LayoutDashboard, Library, ListTodo, Moon, Palette, PanelsTopLeft, Repeat2, Search, Settings, Sparkles, Sun, TrendingUp, Wand2, Workflow, Wrench } from "lucide-react";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { cn, ago } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Job } from "@/lib/types";
import { useApp } from "@/stores/app";
import { Badge, Button, Kbd, Meter, Progress, useClickOutside } from "./ui";

export const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/create", label: "Create", icon: Sparkles },
  { to: "/video", label: "Video Studio", icon: Clapperboard },
  { to: "/image", label: "Image Studio", icon: ImageIcon },
  { to: "/thumbnail", label: "Thumbnail Studio", icon: PanelsTopLeft },
  { to: "/audio", label: "Audio Studio", icon: AudioLines },
  { to: "/repurpose", label: "Repurpose", icon: Repeat2 },
  { to: "/planner", label: "Content Planner", icon: CalendarDays },
  { to: "/growth", label: "Growth Lab", icon: TrendingUp },
  { to: "/automation", label: "Automation", icon: Workflow },
  { to: "/library", label: "Asset Library", icon: Library },
  { to: "/brand", label: "Brand Kit", icon: Palette },
  { to: "/models", label: "Model Center", icon: Brain },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Sidebar() {
  const { collapsed, toggleSidebar, system } = useApp();
  return <aside className={cn("hidden shrink-0 flex-col bg-sidebar transition-[width] duration-200 md:flex", collapsed ? "w-[60px]" : "w-[232px]")} style={{ boxShadow: "inset -1px 0 0 rgb(var(--line)/.07)" }}>
    <div className="flex h-12 items-center gap-2.5 px-4"><div className="grid size-6 shrink-0 place-items-center rounded-[7px] bg-accent text-white"><Clapperboard className="size-3.5" /></div>{!collapsed && <span className="text-[14.5px] font-semibold tracking-tight">Creator Hub</span>}</div>
    <nav className="flex-1 space-y-0.5 overflow-y-auto px-2 py-1" aria-label="Main">
      {NAV.map((n) => <NavLink key={n.to} to={n.to} end={n.end} title={collapsed ? n.label : undefined} className={({ isActive }) => cn("flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13.5px] font-medium transition", isActive ? "bg-accent/10 text-accent" : "text-ink/75 hover:bg-ink/5 hover:text-ink", collapsed && "justify-center px-0")}>
        <n.icon className="size-[17px] shrink-0 stroke-[1.7]" />{!collapsed && n.label}</NavLink>)}
      <div className="my-2 h-px bg-ink/8" />
      {[{ to: "/projects", label: "Projects", icon: FolderKanban }, { to: "/tools", label: "Tools", icon: Wrench }].map((n) => <NavLink key={n.to} to={n.to} title={collapsed ? n.label : undefined} className={({ isActive }) => cn("flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13.5px] font-medium transition", isActive ? "bg-accent/10 text-accent" : "text-ink/75 hover:bg-ink/5 hover:text-ink", collapsed && "justify-center px-0")}><n.icon className="size-[17px] stroke-[1.7]" />{!collapsed && n.label}</NavLink>)}
    </nav>
    {!collapsed && system.ram_total_mb && <div className="space-y-2 px-4 pb-2">
      <Meter label="Memory" used={system.ram_used_mb ?? 0} total={system.ram_total_mb} unit="GB" />
      {system.vram_total_mb ? <Meter label={system.gpu_name?.replace(/NVIDIA GeForce /, "") ?? "GPU"} used={system.vram_used_mb ?? 0} total={system.vram_total_mb} unit="GB" /> : <div className="text-[11.5px] text-muted">CPU mode · no GPU detected</div>}
      {system.loaded && <div className="text-[11.5px] text-muted">Model loaded: <b className="font-medium text-ink">{system.loaded}</b></div>}</div>}
    <button onClick={toggleSidebar} className="m-2 flex h-8 items-center justify-center gap-2 rounded-md text-[12.5px] text-muted hover:bg-ink/5" aria-label="Collapse sidebar"><ChevronsLeft className={cn("size-4 transition", collapsed && "rotate-180")} />{!collapsed && "Collapse"}</button>
  </aside>;
}

function QueuePanel() {
  const { queueOpen, setQueue } = useApp(); const ref = useRef<HTMLDivElement>(null); useClickOutside(ref, () => setQueue(false));
  const qc = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs", "recent"], queryFn: () => api.get<Job[]>("/jobs?limit=12"), refetchInterval: queueOpen ? 1500 : false });
  if (!queueOpen) return null;
  const act = async (id: number, a: string) => { await api.post(`/jobs/${id}/${a}`); qc.invalidateQueries({ queryKey: ["jobs"] }); };
  return <div ref={ref} className="absolute right-4 top-12 z-40 w-[360px] rounded-2xl bg-surface p-2 shadow-pop fade-in">
    <div className="flex items-center justify-between px-2 py-1.5"><span className="text-[13px] font-semibold">Queue</span><button className="text-[12px] text-muted hover:text-ink" onClick={async () => { await api.post("/jobs/clear-finished"); qc.invalidateQueries({ queryKey: ["jobs"] }); }}>Clear finished</button></div>
    <div className="max-h-[420px] overflow-y-auto">{!jobs.data?.length ? <p className="px-2 py-6 text-center text-[13px] text-muted">Nothing running. Long tasks show up here and never block the app.</p> : jobs.data.map((j) => <div key={j.id} className="rounded-lg px-2 py-2 hover:bg-subtle">
      <div className="flex items-center justify-between gap-2"><span className="truncate text-[13px] font-medium">{j.title}</span><Badge tone={j.status === "succeeded" ? "good" : j.status === "failed" ? "bad" : j.status === "running" ? "accent" : "neutral"}>{j.status}</Badge></div>
      {(j.status === "running" || j.status === "queued") && <><Progress value={j.progress} className="mt-1.5" /><div className="mt-1 text-[11.5px] text-muted">{j.stage || (j.lane === "gpu" ? "Waiting for the AI lane" : "Waiting")}</div></>}
      {j.error && <p className="mt-1 line-clamp-2 text-[12px] text-bad">{j.error}</p>}
      <div className="mt-1 flex gap-3 text-[12px] text-muted"><span>{ago(j.created_at)}</span>{["running", "queued"].includes(j.status) && <button className="hover:text-ink" onClick={() => act(j.id, "cancel")}>Cancel</button>}{j.status === "queued" && <button className="hover:text-ink" onClick={() => act(j.id, "pause")}>Pause</button>}{j.status === "paused" && <button className="hover:text-ink" onClick={() => act(j.id, "resume")}>Resume</button>}{["failed", "cancelled", "interrupted"].includes(j.status) && <button className="text-accent" onClick={() => act(j.id, "retry")}>Retry</button>}</div></div>)}</div></div>;
}

function Topbar() {
  const { setPalette, setQueue, queueOpen } = useApp();
  const active = useQuery({ queryKey: ["jobs", "active"], queryFn: () => api.get<Job[]>("/jobs?status=running,queued&limit=20"), refetchInterval: 10000 });
  const n = active.data?.length ?? 0;
  return <div className="flex h-12 shrink-0 items-center gap-2 px-4">
    <button onClick={() => setPalette(true)} className="flex h-8 w-[300px] max-w-[45vw] items-center gap-2 rounded-lg bg-ink/[.05] px-3 text-[13px] text-muted transition hover:bg-ink/[.08]"><Search className="size-3.5" /><span className="flex-1 text-left">Search tools and pages</span><Kbd>Ctrl K</Kbd></button>
    <div className="flex-1" />
    <button onClick={() => setQueue(!queueOpen)} className="relative flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] text-muted hover:bg-ink/5" aria-label="Queue"><ListTodo className="size-4" />{n > 0 ? <span className="font-medium text-accent">{n} running</span> : "Queue"}</button>
  </div>;
}

export function CommandPalette() {
  const { paletteOpen, setPalette } = useApp(); const nav = useNavigate(); const [q, setQ] = useState(""); const [i, setI] = useState(0);
  const tools = useQuery({ queryKey: ["tools"], queryFn: () => api.get<any[]>("/tools"), enabled: paletteOpen });
  const items = useMemo(() => {
    const base = [...NAV.map((n) => ({ label: n.label, hint: "Go to", icon: n.icon, run: () => nav(n.to) })), { label: "Projects", hint: "Go to", icon: FolderKanban, run: () => nav("/projects") }, { label: "Tools directory", hint: "Go to", icon: Wrench, run: () => nav("/tools") },
      { label: "Setup guide", hint: "Action", icon: Wand2, run: () => useApp.getState().setOnboarding(true) }, { label: "Keyboard shortcuts", hint: "Help", icon: Search, run: () => useApp.getState().setShortcuts(true) }, { label: "New project", hint: "Action", icon: FolderKanban, run: () => nav("/projects?new=1") },
      ...(tools.data ?? []).map((t) => ({ label: t.label, hint: t.cat, icon: Wand2, run: () => nav(`/tools?open=${t.id}`) }))];
    const s = q.trim().toLowerCase();
    return s ? base.filter((b) => (b.label + " " + b.hint).toLowerCase().includes(s)).slice(0, 12) : base.slice(0, 12);
  }, [q, tools.data, nav]);
  useEffect(() => { const h = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(!useApp.getState().paletteOpen); } }; window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h); }, [setPalette]);
  useEffect(() => { setI(0); }, [q]); useEffect(() => { if (!paletteOpen) setQ(""); }, [paletteOpen]);
  if (!paletteOpen) return null;
  const go = (k: number) => { items[k]?.run(); setPalette(false); };
  return <div className="fixed inset-0 z-[60] flex items-start justify-center bg-black/30 pt-[14vh] backdrop-blur-[2px]" onMouseDown={(e) => e.target === e.currentTarget && setPalette(false)}>
    <div role="dialog" aria-label="Command palette" className="w-full max-w-xl overflow-hidden rounded-2xl bg-surface shadow-pop fade-in">
      <div className="flex items-center gap-2.5 border-b px-4"><Search className="size-4 text-muted" /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a page, tool or action…" className="h-12 flex-1 bg-transparent text-[15px] outline-none placeholder:text-faint"
        onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); } else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); } else if (e.key === "Enter") go(i); else if (e.key === "Escape") setPalette(false); }} /></div>
      <ul className="max-h-[360px] overflow-y-auto p-1.5">{items.length === 0 && <li className="px-3 py-6 text-center text-[13px] text-muted">No matches</li>}{items.map((it, k) => <li key={it.label + k}><button onMouseEnter={() => setI(k)} onClick={() => go(k)} className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-[14px]", k === i && "bg-accent/10")}><it.icon className="size-4 text-muted" /><span className="flex-1">{it.label}</span><span className="text-[12px] text-muted">{it.hint}</span></button></li>)}</ul>
    </div></div>;
}

function Toasts() {
  const { toasts, dismiss } = useApp();
  return <div className="pointer-events-none fixed bottom-4 right-4 z-[70] flex flex-col gap-2">{toasts.map((t) => <button key={t.id} onClick={() => dismiss(t.id)} className={cn("pointer-events-auto max-w-sm rounded-xl px-4 py-2.5 text-left text-[13px] shadow-pop fade-in", t.tone === "bad" ? "bg-bad text-white" : t.tone === "good" ? "bg-ink text-bg" : "bg-ink text-bg")}>{t.text}</button>)}</div>;
}

export default function Shell() {
  const loc = useLocation(); useGlobalShortcuts();
  return <div className="flex h-full"><a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[100] focus:rounded-lg focus:bg-accent focus:px-3 focus:py-2 focus:text-white">Skip to content</a><Sidebar />
    <div className="relative flex min-w-0 flex-1 flex-col"><Topbar /><QueuePanel />
      <main id="main" tabIndex={-1} key={loc.pathname} className="min-h-0 flex-1 overflow-y-auto px-4 pb-10 pt-2 md:px-8 fade-in"><div className="mx-auto max-w-[1280px]"><Outlet /></div></main></div>
    <CommandPalette /><Toasts /><Onboarding /><Shortcuts /></div>;
}
