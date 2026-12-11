import { useQuery } from "@tanstack/react-query";
import { ImageIcon, Sparkles, Wand2 } from "lucide-react";
import React, { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AssetField, JobStatus, ResultAssets } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, KV, PageHeader, Select, Tabs, Textarea } from "@/components/ui";
import { api, assetUrl } from "@/lib/api";
import { mb } from "@/lib/format";
import { useProjects, useStartJob } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

type Tab = "generate" | "edit" | "meme";
export default function ImageStudio() {
  const [sp, setSp] = useSearchParams(); const tab = (sp.get("tab") as Tab) || "generate";
  return <div><PageHeader title="Image Studio" subtitle="Generate with a local model through ComfyUI, and edit images with built-in tools. Originals are never overwritten." tabs={<Tabs value={tab} onChange={(t) => setSp({ tab: t })} tabs={[{ id: "generate", label: "Generate" }, { id: "edit", label: "Edit tools" }, { id: "meme", label: "Meme" }]} />} />
    {tab === "generate" && <Generate />}{tab === "edit" && <EditTools />}{tab === "meme" && <Meme />}</div>;
}

const SIZES = [["512 × 512", 512, 512], ["768 × 432 (16:9)", 768, 432], ["432 × 768 (9:16)", 432, 768], ["640 × 640", 640, 640], ["1024 × 576", 1024, 576], ["1024 × 1024", 1024, 1024]] as const;
function Generate() {
  const st = useQuery({ queryKey: ["image-status"], queryFn: () => api.get<any>("/image/status"), refetchInterval: 8000 }); const projects = useProjects(); const toast = useApp((s) => s.toast);
  const [f, setF] = useState<any>({ prompt: "", negative: "", size: 0, steps: "", cfg: 7, seed: -1, count: 1, model_id: "", strength: 0.6 }); const [init, setInit] = useState<Asset | null>(null); const [project, setProject] = useState("");
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v })); const job = useStartJob("/image/generate"); const enh = useStartJob("/image/enhance-prompt");
  const model = st.data?.models.find((m: any) => String(m.id) === f.model_id) ?? st.data?.models.find((m: any) => m.is_default) ?? st.data?.models[0]; const est = model?.estimate;
  const [, w, h] = SIZES[f.size];
  const run = () => job.start({ prompt: f.prompt, negative: f.negative, width: w, height: h, steps: f.steps ? +f.steps : null, cfg: +f.cfg, seed: +f.seed, count: +f.count, model_id: model?.id ?? null, init_asset_id: init?.id ?? null, strength: +f.strength, project_id: project ? +project : null });
  const blocked = st.data && (!st.data.models.length);
  return <div className="grid gap-6 lg:grid-cols-[400px_1fr]"><Card className="space-y-4 p-5">
    {st.data && <div className="space-y-1 rounded-lg bg-subtle p-3 text-[12.5px]"><KV k="ComfyUI" v={st.data.comfyui_running ? <Badge tone="good">Running</Badge> : st.data.comfyui_configured ? <Badge>Will start on demand</Badge> : <Badge tone="warn">Not set up</Badge>} /><KV k="Image model" v={model ? model.name : <Badge tone="warn">None installed</Badge>} />{est && <><KV k="GPU memory needed" v={mb(est.vram_mb)} />{est.vram_low_mb ? <KV k="…in low-memory mode" v={mb(est.vram_low_mb)} /> : null}<KV k="Speed" v={est.speed ?? "—"} /></>}</div>}
    <Field label="Prompt"><Textarea rows={4} value={f.prompt} onChange={(e) => set("prompt", e.target.value)} placeholder="A cozy desk setup at sunrise, soft light, 35mm photo" /></Field>
    <div className="flex items-center gap-2"><Button size="sm" icon={<Wand2 className="size-3.5" />} disabled={!f.prompt.trim() || enh.running} loading={enh.starting} onClick={() => enh.start({ prompt: f.prompt })}>Improve prompt with my writing model</Button></div><JobStatus j={enh} compact />{enh.done && enh.result.variants?.[0] && <div className="rounded-lg bg-subtle p-3 text-[13px]">{enh.result.variants[0]}<div className="mt-2"><Button size="sm" onClick={() => { set("prompt", enh.result.variants[0]); enh.reset(); }}>Use this</Button></div></div>}
    <Field label="Avoid (negative prompt)"><Input value={f.negative} onChange={(e) => set("negative", e.target.value)} placeholder="blurry, text, watermark" /></Field>
    <div className="grid grid-cols-2 gap-3"><Field label="Size"><Select value={f.size} onChange={(e) => set("size", +e.target.value)}>{SIZES.map((s, i) => <option key={i} value={i}>{s[0]}</option>)}</Select></Field><Field label="Images"><Select value={f.count} onChange={(e) => set("count", e.target.value)}>{[1, 2, 4].map((n) => <option key={n}>{n}</option>)}</Select></Field></div>
    {st.data?.models.length > 1 && <Field label="Model"><Select value={f.model_id} onChange={(e) => set("model_id", e.target.value)}><option value="">Default</option>{st.data.models.map((m: any) => <option key={m.id} value={m.id}>{m.name}</option>)}</Select></Field>}
    <div className="grid grid-cols-3 gap-3"><Field label="Steps"><Input type="number" placeholder="auto" value={f.steps} onChange={(e) => set("steps", e.target.value)} /></Field><Field label="Guidance"><Input type="number" value={f.cfg} onChange={(e) => set("cfg", e.target.value)} /></Field><Field label="Seed"><Input type="number" value={f.seed} onChange={(e) => set("seed", e.target.value)} /></Field></div>
    <Field label="Start from an image (optional)" hint="Image-to-image: the result follows this picture."><AssetField kinds={["image"]} value={init} onChange={setInit} /></Field>{init && <Field label={`Change amount ${Math.round(f.strength * 100)}%`}><input type="range" min={0.1} max={1} step={0.05} value={f.strength} onChange={(e) => set("strength", +e.target.value)} className="w-full" /></Field>}
    <Field label="Project"><Select value={project} onChange={(e) => setProject(e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
    <Button variant="primary" size="lg" className="w-full" disabled={f.prompt.trim().length < 2 || job.running} loading={job.starting} icon={<Sparkles className="size-4" />} onClick={run}>Generate</Button></Card>
    <div className="space-y-4">{blocked && <Card className="p-5 text-[13.5px]"><div className="mb-1 font-semibold">Image generation isn’t set up yet</div><p className="text-muted">{st.data.hint}</p><div className="mt-3 flex gap-2"><a href="/models"><Button variant="primary" size="sm">Open Model Center</Button></a><a href="/settings"><Button size="sm">Engine settings</Button></a></div></Card>}
      <JobStatus j={job} onRetry={run} />{job.done && <><ResultAssets ids={job.result.asset_ids ?? []} /><p className="text-[12px] text-faint">Prompt, seed and settings are stored with each image so you can reproduce it.</p></>}
      {!job.jobId && !blocked && <Card><EmptyState icon={<ImageIcon />} title="Describe an image" body="Generation runs on your GPU. If memory is tight, the app uses a smaller size or low-memory mode and tells you." /></Card>}</div></div>;
}

/** Drag a rectangle on the image; returns it in image pixels. */
function RectPicker({ asset, rect, onChange }: { asset: Asset; rect: { x: number; y: number; w: number; h: number } | null; onChange: (r: any) => void }) {
  const img = useRef<HTMLImageElement>(null); const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const pos = (e: React.PointerEvent) => { const b = img.current!.getBoundingClientRect(); const sx = img.current!.naturalWidth / b.width; return { x: Math.max(0, Math.min(img.current!.naturalWidth, (e.clientX - b.left) * sx)), y: Math.max(0, Math.min(img.current!.naturalHeight, (e.clientY - b.top) * sx)) }; };
  const scale = img.current ? img.current.getBoundingClientRect().width / img.current.naturalWidth : 1;
  return <div className="relative inline-block max-w-full select-none touch-none" onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); setDrag(pos(e)); onChange(null); }} onPointerMove={(e) => { if (!drag) return; const p = pos(e); onChange({ x: Math.round(Math.min(drag.x, p.x)), y: Math.round(Math.min(drag.y, p.y)), w: Math.round(Math.abs(p.x - drag.x)), h: Math.round(Math.abs(p.y - drag.y)) }); }} onPointerUp={() => setDrag(null)}>
    <img ref={img} src={assetUrl(asset.id)} alt="" draggable={false} className="max-h-[60vh] max-w-full rounded-lg checker" />{rect && rect.w > 2 && <div className="pointer-events-none absolute border-2 border-accent bg-accent/20" style={{ left: rect.x * scale, top: rect.y * scale, width: rect.w * scale, height: rect.h * scale }} />}</div>;
}

const TOOLS = [["image_remove_bg", "Remove background"], ["image_replace_bg", "Replace background"], ["image_upscale", "Upscale"], ["image_inpaint", "Remove an object"], ["image_crop", "Crop"], ["image_resize", "Resize"], ["image_convert", "Convert format"]] as const;
function EditTools() {
  const [tool, setTool] = useState<string>(TOOLS[0][0]); const [asset, setAsset] = useState<Asset | null>(null); const [rect, setRect] = useState<any>(null); const [p, setP] = useState<any>({ color: "#ffffff", blur: 0, factor: 2, width: 1080, height: "", format: "png", radius: 5 }); const job = useStartJob("/media/op");
  const set = (k: string, v: any) => setP({ ...p, [k]: v }); const needRect = tool === "image_inpaint" || tool === "image_crop";
  const body = () => ({ op: tool, asset_id: asset!.id, ...(tool === "image_replace_bg" ? { color: p.blur > 0 ? null : p.color, blur: +p.blur } : {}), ...(tool === "image_upscale" ? { factor: +p.factor } : {}), ...(needRect ? rect : {}), ...(tool === "image_inpaint" ? { radius: +p.radius } : {}), ...(tool === "image_resize" ? { width: +p.width || null, height: p.height ? +p.height : null } : {}), ...(tool === "image_convert" ? { format: p.format } : {}) });
  return <div className="grid gap-6 lg:grid-cols-[360px_1fr]"><Card className="space-y-4 p-5"><Field label="Tool"><Select value={tool} onChange={(e) => { setTool(e.target.value); setRect(null); job.reset(); }}>{TOOLS.map(([id, l]) => <option key={id} value={id}>{l}</option>)}</Select></Field><Field label="Image"><AssetField kinds={["image"]} value={asset} onChange={(a) => { setAsset(a); setRect(null); }} /></Field>
    {tool === "image_remove_bg" && <p className="text-[12.5px] text-muted">Uses a classic cut-out algorithm (GrabCut) that works best on a clear subject against a simpler background. It isn’t an AI model, so fine hair edges may need touch-ups.</p>}
    {tool === "image_replace_bg" && <><Field label="New background color"><input type="color" value={p.color} onChange={(e) => set("color", e.target.value)} className="h-9 w-16" /></Field><Field label={`…or blur the original (${p.blur})`}><input type="range" min={0} max={40} value={p.blur} onChange={(e) => set("blur", +e.target.value)} className="w-full" /></Field></>}
    {tool === "image_upscale" && <Field label="Scale"><Select value={p.factor} onChange={(e) => set("factor", e.target.value)}>{[2, 3, 4].map((n) => <option key={n} value={n}>{n}×</option>)}</Select></Field>}
    {tool === "image_inpaint" && <><p className="text-[12.5px] text-muted">Drag a box over the object to remove. The area is filled from its surroundings, so small objects on simple backgrounds work best.</p><Field label={`Fill radius ${p.radius}`}><input type="range" min={1} max={20} value={p.radius} onChange={(e) => set("radius", +e.target.value)} className="w-full" /></Field></>}
    {tool === "image_crop" && <p className="text-[12.5px] text-muted">Drag a box on the image to choose the area to keep.</p>}
    {tool === "image_resize" && <div className="grid grid-cols-2 gap-3"><Field label="Width"><Input type="number" value={p.width} onChange={(e) => set("width", e.target.value)} /></Field><Field label="Height"><Input type="number" placeholder="auto" value={p.height} onChange={(e) => set("height", e.target.value)} /></Field></div>}
    {tool === "image_convert" && <Field label="Format"><Select value={p.format} onChange={(e) => set("format", e.target.value)}>{["png", "jpg", "webp"].map((f) => <option key={f}>{f}</option>)}</Select></Field>}
    <Button variant="primary" disabled={!asset || (needRect && !(rect && rect.w > 2 && rect.h > 2)) || job.running} loading={job.starting} onClick={() => job.start(body())}>Apply</Button><JobStatus j={job} onRetry={() => job.start(body())} /></Card>
    <div className="space-y-4">{asset ? (needRect ? <RectPicker asset={asset} rect={rect} onChange={setRect} /> : null) : <Card><EmptyState icon={<ImageIcon />} title="Choose an image" /></Card>}{job.done && <ResultAssets ids={[job.result.asset_id]} />}</div></div>;
}

function Meme() {
  const [asset, setAsset] = useState<Asset | null>(null); const [top, setTop] = useState(""); const [bottom, setBottom] = useState(""); const job = useStartJob("/media/op");
  const run = () => job.start({ op: "image_meme", asset_id: asset!.id, top, bottom });
  return <div className="grid gap-6 lg:grid-cols-[360px_1fr]"><Card className="space-y-4 p-5"><Field label="Image"><AssetField kinds={["image"]} value={asset} onChange={setAsset} /></Field><Field label="Top text"><Input value={top} onChange={(e) => setTop(e.target.value)} /></Field><Field label="Bottom text"><Input value={bottom} onChange={(e) => setBottom(e.target.value)} /></Field><Button variant="primary" disabled={!asset || (!top && !bottom) || job.running} loading={job.starting} onClick={run}>Create meme</Button><JobStatus j={job} onRetry={run} /></Card><div>{job.done ? <ResultAssets ids={[job.result.asset_id]} /> : asset && <img src={assetUrl(asset.id)} alt="" className="max-h-[60vh] rounded-lg" />}</div></div>;
}
