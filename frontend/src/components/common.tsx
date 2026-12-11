import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, FileAudio, FileText, Film, Image as ImageIcon, Plus, Upload, X } from "lucide-react";
import React, { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, assetUrl, downloadUrl } from "@/lib/api";
import { bytes, cn, dur } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";
import { Badge, Button, EmptyState, Input, Modal, Progress, Spinner } from "./ui";

export function KindIcon({ kind, className }: { kind: string; className?: string }) {
  const I = kind === "video" ? Film : kind === "audio" ? FileAudio : kind === "image" ? ImageIcon : FileText;
  return <I className={className ?? "size-5"} />;
}

export function AssetThumb({ asset, className }: { asset: Pick<Asset, "id" | "kind" | "name">; className?: string }) {
  const [bad, setBad] = useState(false);
  return <div className={cn("relative flex items-center justify-center overflow-hidden rounded-lg bg-subtle text-faint", className)}>
    {(asset.kind === "image" || asset.kind === "video") && !bad ? <img src={assetUrl(asset.id, "thumb")} alt={asset.name} loading="lazy" onError={() => setBad(true)} className="size-full object-cover" /> : <KindIcon kind={asset.kind} className="size-7 stroke-[1.4]" />}
  </div>;
}

/** Shows the state of a background job: progress, live stage, cancel, retry and an honest message with an install link when a model is missing. */
export function JobStatus({ j, onRetry, compact }: { j: ReturnType<typeof import("@/lib/hooks").useJob>; onRetry?: () => void; compact?: boolean }) {
  const qc = useQueryClient();
  if (!j.job) return null;
  if (j.running) return <div className={cn("rounded-lg bg-accent/[.06] px-3 py-2.5", compact && "py-2")}>
    <div className="mb-1.5 flex items-center justify-between text-[12.5px]"><span className="text-accent">{j.stage || (j.job.status === "queued" ? "Waiting in the queue…" : "Working…")}</span>
      <button className="text-muted hover:text-ink" onClick={async () => { await api.post(`/jobs/${j.job!.id}/cancel`); qc.invalidateQueries({ queryKey: ["job", j.job!.id] }); }}>Cancel</button></div>
    <Progress value={j.progress} indeterminate={j.progress < 0.02} /></div>;
  if (j.failed) {
    const missing = j.code === "model_missing" || j.code === "insufficient_resources";
    return <div className="flex gap-2.5 rounded-lg bg-warn/10 px-3 py-2.5 text-[13px]"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" />
      <div className="min-w-0 flex-1"><div className="font-medium text-warn">{j.code === "model_missing" ? "A model or engine is needed" : j.code === "insufficient_resources" ? "Not enough memory for this" : "That didn’t work"}</div>
        <p className="mt-0.5 break-words text-muted">{j.error}</p>
        {j.details?.install_hint && <p className="mt-1 text-muted">{j.details.install_hint}</p>}
        <div className="mt-2 flex gap-2">{missing && <Link to="/models"><Button size="sm" variant="primary">Open Model Center</Button></Link>}{onRetry && <Button size="sm" onClick={onRetry}>Try again</Button>}</div></div></div>;
  }
  if (j.cancelled) return <div className="rounded-lg bg-ink/5 px-3 py-2 text-[13px] text-muted">Cancelled.</div>;
  return null;
}

export function AssetPicker({ open, onClose, onPick, kinds, title = "Choose from library", multiple }: { open: boolean; onClose: () => void; onPick: (a: Asset[]) => void; kinds?: string[]; title?: string; multiple?: boolean }) {
  const [q, setQ] = useState(""); const dq = useDebounced(q); const [sel, setSel] = useState<Asset[]>([]); const fileRef = useRef<HTMLInputElement>(null);
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const list = useQuery({ queryKey: ["assets", "picker", kinds, dq], queryFn: () => api.get<{ items: Asset[] }>(`/assets?limit=120${kinds ? `&kind=${kinds.join(",")}` : ""}${dq ? `&q=${encodeURIComponent(dq)}` : ""}`), enabled: open });
  const up = useMutation({ mutationFn: (f: File) => api.upload<Asset>(f, f.name), onSuccess: (a) => { qc.invalidateQueries({ queryKey: ["assets"] }); if (!multiple) { onPick([a]); onClose(); } else setSel((s) => [...s, a]); }, onError: (e: Error) => toast(e.message, "bad") });
  const toggle = (a: Asset) => { if (!multiple) { onPick([a]); onClose(); return; } setSel((s) => (s.find((x) => x.id === a.id) ? s.filter((x) => x.id !== a.id) : [...s, a])); };
  return <Modal open={open} onClose={onClose} title={title} wide footer={<>
    <input ref={fileRef} type="file" hidden accept={kinds?.map((k) => ({ video: "video/*", image: "image/*", audio: "audio/*", subtitle: ".srt,.vtt,.ass", text: ".txt,.md,.json" } as any)[k]).filter(Boolean).join(",")} onChange={(e) => e.target.files?.[0] && up.mutate(e.target.files[0])} />
    <Button onClick={() => fileRef.current?.click()} loading={up.isPending} icon={<Upload className="size-3.5" />}>Import file…</Button>
    <div className="flex-1" /><Button onClick={onClose}>Cancel</Button>{multiple && <Button variant="primary" disabled={!sel.length} onClick={() => { onPick(sel); setSel([]); onClose(); }}>Use {sel.length || ""} selected</Button>}</>}>
    <Input placeholder="Search your library" value={q} onChange={(e) => setQ(e.target.value)} className="mb-3" autoFocus />
    {list.isLoading ? <div className="flex justify-center py-10"><Spinner /></div> : !list.data?.items.length ? <EmptyState icon={<Upload />} title="Nothing here yet" body="Import a file to get started. Your originals are copied into the library and never modified." /> :
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-4">{list.data.items.map((a) => { const on = !!sel.find((x) => x.id === a.id); return <button key={a.id} onClick={() => toggle(a)} className={cn("group relative text-left", on && "rounded-lg ring-2 ring-accent")}>
        <AssetThumb asset={a} className="aspect-video w-full" />{on && <span className="absolute right-1.5 top-1.5 grid size-5 place-items-center rounded-full bg-accent text-white"><Check className="size-3" /></span>}
        <div className="mt-1 truncate text-[12.5px] font-medium">{a.name}</div><div className="text-[11.5px] text-muted">{a.kind}{a.duration ? ` · ${dur(a.duration)}` : ""} · {bytes(a.size)}</div></button>; })}</div>}
  </Modal>;
}

/** A button + label that lets the user pick one library asset. */
export function AssetField({ value, onChange, kinds, placeholder = "Choose a file…" }: { value: Asset | null; onChange: (a: Asset | null) => void; kinds?: string[]; placeholder?: string }) {
  const [open, setOpen] = useState(false);
  return <>
    <div className="flex items-center gap-2">
      <button onClick={() => setOpen(true)} className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md bg-surface p-1.5 text-left hairline hover:bg-subtle">
        {value ? <><AssetThumb asset={value} className="size-9 shrink-0" /><span className="min-w-0"><span className="block truncate text-[13px] font-medium">{value.name}</span><span className="block text-[11.5px] text-muted">{value.kind}{value.duration ? ` · ${dur(value.duration)}` : ""}</span></span></> : <span className="px-2 py-1.5 text-[13px] text-muted">{placeholder}</span>}
      </button>{value && <button aria-label="Clear" className="rounded p-1 text-muted hover:bg-ink/5" onClick={() => onChange(null)}><X className="size-4" /></button>}</div>
    <AssetPicker open={open} onClose={() => setOpen(false)} kinds={kinds} onPick={(a) => onChange(a[0])} />
  </>;
}

export function Player({ asset, className, videoRef, src }: { asset: Asset; className?: string; videoRef?: React.RefObject<HTMLVideoElement>; src?: string }) {
  if (asset.kind === "video") return <video ref={videoRef} controls src={src ?? assetUrl(asset.id)} className={cn("w-full rounded-lg bg-black", className)} />;
  if (asset.kind === "audio") return <audio controls src={assetUrl(asset.id)} className="w-full" />;
  if (asset.kind === "image") return <img src={assetUrl(asset.id)} alt={asset.name} className={cn("max-h-full w-full rounded-lg object-contain checker", className)} />;
  return null;
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return <Button size="sm" variant="ghost" onClick={async () => { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }}>{done ? "Copied" : label}</Button>;
}

export function ModelBanner({ task, label, body }: { task: string; label: string; body?: string }) {
  const models = useQuery({ queryKey: ["models", "installed"], queryFn: () => api.get<any[]>("/models/installed") });
  if (models.isLoading || models.data?.some((m) => m.task === task && m.status === "ready")) return null;
  return <div className="mb-4 flex items-center gap-3 rounded-xl bg-warn/10 px-4 py-3 text-[13px]"><AlertTriangle className="size-4 shrink-0 text-warn" />
    <div className="flex-1"><b className="font-medium">{label} isn’t set up yet.</b> <span className="text-muted">{body ?? "Install a model to use this feature. Nothing is downloaded until you confirm."}</span></div><Link to="/models"><Button size="sm" variant="primary">Open Model Center</Button></Link></div>;
}

export function Skeleton({ className }: { className?: string }) { return <div className={cn("animate-pulse rounded-md bg-ink/6", className)} />; }
export { Plus };

/** Shows output assets of a finished job: preview, download, and a link to the library. */
export function ResultAssets({ ids }: { ids: number[] }) {
  const q = useQuery({ queryKey: ["assets", "result", ids.join(",")], queryFn: () => Promise.all(ids.map((i) => api.get<Asset>(`/assets/${i}`))), enabled: ids.length > 0 });
  if (!q.data?.length) return null;
  return <div className="grid gap-3 sm:grid-cols-2">{q.data.map((a) => <div key={a.id} className="rounded-xl bg-surface p-3 shadow-card hairline">
    {["video", "audio", "image"].includes(a.kind) ? <Player asset={a} className="max-h-72 w-full" /> : <AssetThumb asset={a} className="aspect-video w-full" />}
    <div className="mt-2 flex items-center justify-between gap-2"><span className="truncate text-[13px] font-medium">{a.name}</span><a href={downloadUrl(a.id)}><Button size="sm">Download</Button></a></div>
    <Link to="/library" className="text-[12px] text-accent">Saved in your library</Link></div>)}</div>;
}
