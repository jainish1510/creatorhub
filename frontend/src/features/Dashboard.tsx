import { useQuery } from "@tanstack/react-query";
import { AudioLines, CalendarDays, Clapperboard, FolderPlus, Image as ImageIcon, PanelsTopLeft, Sparkles, Star } from "lucide-react";
import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { AssetThumb, KindIcon, Skeleton } from "@/components/common";
import { Badge, Button, Card, EmptyState, Meter, Progress, Section } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, bytes, dateTime } from "@/lib/format";
import { useApp } from "@/stores/app";

const TASKS: [string, string][] = [["instruction", "Writing model"], ["speech_recognition", "Speech recognition"], ["text_to_speech", "Text-to-speech"], ["image_generation", "Image generation"]];

export default function Dashboard() {
  const d = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<any>("/dashboard"), refetchInterval: 8000 });
  const hw = useQuery({ queryKey: ["hardware"], queryFn: () => api.get<any>("/system/hardware") });
  const nav = useNavigate();
  const quick = [
    { label: "Write a script", icon: Sparkles, to: "/create" }, { label: "Find clips", icon: Clapperboard, to: "/video?tab=clips" }, { label: "Generate image", icon: ImageIcon, to: "/image" },
    { label: "Voiceover", icon: AudioLines, to: "/audio" }, { label: "Thumbnail", icon: PanelsTopLeft, to: "/thumbnail" }, { label: "Plan a post", icon: CalendarDays, to: "/planner" }, { label: "New project", icon: FolderPlus, to: "/projects?new=1" },
  ];
  const x = d.data;
  return <div>
    <div className="mb-6 pt-2"><h1 className="text-[30px] font-semibold tracking-tight">Good to see you.</h1><p className="mt-1 text-[14px] text-muted">Everything runs on this computer. Pick up where you left off, or start something new. <button className="text-accent" onClick={() => useApp.getState().setOnboarding(true)}>Setup guide</button> · <button className="text-accent" onClick={() => useApp.getState().setShortcuts(true)}>Keyboard shortcuts</button></p></div>
    <div className="mb-8 flex flex-wrap gap-2">{quick.map((q) => <Link key={q.label} to={q.to}><Button size="lg" className="!rounded-xl" icon={<q.icon className="size-4" />}>{q.label}</Button></Link>)}</div>
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        <Section title="Recent projects" action={<Link to="/projects" className="text-[12.5px] text-accent">All projects</Link>}>
          {d.isLoading ? <Skeleton className="h-28" /> : !x?.projects.length ? <Card><EmptyState icon={<FolderPlus />} title="No projects yet" body="A project keeps a video, its scripts, clips and exports together." action={<Button variant="primary" onClick={() => nav("/projects?new=1")}>Create a project</Button>} /></Card> :
            <div className="grid gap-3 sm:grid-cols-2">{x.projects.map((p: any) => <Link key={p.id} to={`/projects/${p.id}`}><Card className="p-4 transition hover:shadow-pop"><div className="flex items-center justify-between"><span className="truncate text-[14.5px] font-semibold">{p.name}</span>{p.favorite && <Star className="size-3.5 fill-warn text-warn" />}</div><div className="mt-1 text-[12.5px] text-muted">{p.kind} · updated {ago(p.updated_at)}</div></Card></Link>)}</div>}
        </Section>
        <div className="grid gap-6 md:grid-cols-2">
          <Section title="Drafts" action={<Link to="/create" className="text-[12.5px] text-accent">Write</Link>}><Card className="divide-y">{!x?.drafts.length ? <p className="p-5 text-[13px] text-muted">No drafts yet. Generated content you save appears here.</p> : x.drafts.map((dr: any) => <Link key={dr.id} to="/planner?tab=drafts" className="block px-4 py-2.5 hover:bg-subtle"><div className="flex items-center justify-between gap-2"><span className="truncate text-[13.5px] font-medium">{dr.title || dr.kind || "Untitled"}</span><Badge>{dr.platform || "draft"}</Badge></div><p className="mt-0.5 line-clamp-1 text-[12.5px] text-muted">{dr.body}</p></Link>)}</Card></Section>
          <Section title="Recent exports"><Card className="divide-y">{!x?.exports.length ? <p className="p-5 text-[13px] text-muted">Rendered videos and clips will appear here.</p> : x.exports.map((a: any) => <Link key={a.id} to="/library" className="flex items-center gap-3 px-4 py-2 hover:bg-subtle"><AssetThumb asset={a} className="size-10 shrink-0" /><div className="min-w-0"><div className="truncate text-[13.5px] font-medium">{a.name}</div><div className="text-[12px] text-muted">{bytes(a.size)} · {ago(a.created_at)}</div></div></Link>)}</Card></Section>
        </div>
        <Section title="Recent generations"><Card className="divide-y">{!x?.generations.length ? <p className="p-5 text-[13px] text-muted">Text and images you generate are logged here with their settings, so you can reproduce them.</p> : x.generations.map((g: any) => <div key={g.id} className="flex items-center gap-3 px-4 py-2.5"><Badge tone="accent">{g.kind}</Badge><span className="flex-1 truncate text-[13.5px]">{g.title}</span><span className="text-[12px] text-muted">{g.model_name ? g.model_name.split("·")[0] + " · " : ""}{ago(g.created_at)}</span></div>)}</Card></Section>
      </div>
      <div className="space-y-6">
        <Section title="Queue"><Card className="divide-y">{!x?.jobs.filter((j: any) => ["running", "queued"].includes(j.status)).length ? <p className="p-5 text-[13px] text-muted">Nothing running. Generation happens in the background.</p> : x.jobs.filter((j: any) => ["running", "queued"].includes(j.status)).map((j: any) => <div key={j.id} className="px-4 py-3"><div className="flex justify-between text-[13px]"><span className="font-medium">{j.title}</span><span className="text-muted">{j.status}</span></div><Progress className="mt-2" value={j.progress} /><div className="mt-1 text-[12px] text-muted">{j.stage}</div></div>)}</Card></Section>
        <Section title="This computer">
          <Card className="space-y-3 p-4">
            {hw.data ? <>
              <div className="flex items-center justify-between"><span className="text-[13px] font-medium">{hw.data.gpus[0]?.name ?? "No GPU detected"}</span><Badge tone={hw.data.tier === "cpu-only" ? "warn" : "good"}>{hw.data.tier}</Badge></div>
              <Meter label="RAM available" used={hw.data.ram_total_mb - hw.data.ram_available_mb} total={hw.data.ram_total_mb} unit="GB" />
              {hw.data.gpus[0] && <Meter label="VRAM" used={hw.data.gpus[0].vram_used_mb} total={hw.data.gpus[0].vram_total_mb} unit="GB" />}
              <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 border-t pt-3 text-[12.5px]">{Object.entries({ FFmpeg: hw.data.tools.ffmpeg, "llama.cpp": hw.data.tools.llama_server, Ollama: hw.data.tools.ollama, ComfyUI: hw.data.tools.comfyui, Whisper: hw.data.tools.faster_whisper, Piper: hw.data.tools.piper }).map(([k, v]) => <div key={k} className="flex items-center gap-1.5"><span className={`size-1.5 rounded-full ${v ? "bg-good" : "bg-faint"}`} />{k}</div>)}</div></> : <Skeleton className="h-24" />}
          </Card>
        </Section>
        <Section title="Models" action={<Link to="/models" className="text-[12.5px] text-accent">Model Center</Link>}>
          <Card className="divide-y">{TASKS.map(([t, label]) => { const m = x?.models_by_task?.[t]; const def = m?.find((i: any) => i.default) ?? m?.[0]; return <Link key={t} to="/models" className="flex items-center justify-between px-4 py-2.5 hover:bg-subtle"><span className="text-[13px]">{label}</span>{def ? <span className="max-w-[55%] truncate text-[12.5px] text-good">{def.name}</span> : <span className="text-[12.5px] text-warn">Not installed</span>}</Link>; })}</Card>
        </Section>
        <Section title="Coming up" action={<Link to="/planner" className="text-[12.5px] text-accent">Planner</Link>}><Card className="divide-y">{!x?.calendar.length ? <p className="p-5 text-[13px] text-muted">Nothing planned. Scheduling here is a local reminder; nothing is posted for you.</p> : x.calendar.map((e: any) => <div key={e.id} className="flex items-center justify-between gap-2 px-4 py-2.5"><span className="truncate text-[13.5px]">{e.title}</span><span className="shrink-0 text-[12px] text-muted">{dateTime(e.planned_at)}</span></div>)}</Card></Section>
        <Section title="Storage"><Card className="space-y-2 p-4">{x && Object.entries<number>({ Library: x.storage.assets_total, Models: x.storage.models, Projects: x.storage.projects, Trash: x.storage.trash }).map(([k, v]) => <div key={k} className="flex justify-between text-[13px]"><span className="text-muted">{k}</span><span className="font-medium tabular-nums">{bytes(v)}</span></div>)}</Card></Section>
      </div>
    </div>
    <div className="mt-6 grid gap-6 md:grid-cols-2">
      <Section title="Favorite tools"><Card className="p-3">{!x?.favorite_tools.length ? <p className="p-2 text-[13px] text-muted">Star tools in the <Link to="/tools" className="text-accent">Tools directory</Link> to pin them here.</p> : <div className="flex flex-wrap gap-2">{x.favorite_tools.map((t: string) => <Link key={t} to={`/tools?open=${t}`}><Button size="sm">{t.replace(/_/g, " ")}</Button></Link>)}</div>}</Card></Section>
      <Section title="Project activity"><Card className="divide-y">{!x?.activity.length ? <p className="p-5 text-[13px] text-muted">Activity appears as you work.</p> : x.activity.slice(0, 6).map((a: any, i: number) => <Link key={i} to={a.link} className="flex justify-between gap-3 px-4 py-2 text-[13px] hover:bg-subtle"><span className="truncate">{a.text}</span><span className="shrink-0 text-[12px] text-muted">{ago(a.at)}</span></Link>)}</Card></Section>
    </div>
  </div>;
}
