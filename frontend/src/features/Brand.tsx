import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plus, Trash2 } from "lucide-react";
import React, { useEffect, useState } from "react";
import { AssetField } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Spinner, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { ShieldCheck } from "lucide-react";
import { useApp } from "@/stores/app";

const blank = { name: "My brand", channel_name: "", description: "", tone: "", audience: "", colors: ["#0071e3", "#1d1d1f", "#f5f5f7"], fonts: [] as string[], hashtags: [] as string[], logo_asset_id: null as number | null, profile_asset_id: null as number | null, intro_asset_id: null as number | null, outro_asset_id: null as number | null, thumbnail_style: {}, export_prefs: {} };

export default function Brand() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const kits = useQuery({ queryKey: ["brand"], queryFn: () => api.get<any[]>("/brand") });
  const [id, setId] = useState<number | null>(null); const [f, setF] = useState<any>(null); const [assets, setAssets] = useState<Record<string, any>>({});
  useEffect(() => { if (kits.data && id === null && kits.data.length) setId(kits.data.find((k) => k.active)?.id ?? kits.data[0].id); }, [kits.data]);
  useEffect(() => { const k = kits.data?.find((x) => x.id === id); if (k) { setF(k); resolve(k); } }, [id, kits.data]);
  async function resolve(k: any) { const out: Record<string, any> = {}; for (const key of ["logo_asset_id", "profile_asset_id", "intro_asset_id", "outro_asset_id"]) if (k[key]) { try { out[key] = await api.get(`/assets/${k[key]}`); } catch { /* removed */ } } setAssets(out); }
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => { await api.put(`/brand/${id}`, f); qc.invalidateQueries({ queryKey: ["brand"] }); toast("Brand kit saved", "good"); };
  const create = async () => { const k: any = await api.post("/brand", { ...blank, name: `Brand ${((kits.data?.length ?? 0) + 1)}` }); qc.invalidateQueries({ queryKey: ["brand"] }); setId(k.id); };
  const asset = (key: string, label: string, kinds: string[]) => <Field label={label}><AssetField kinds={kinds} value={assets[key] ?? null} onChange={(a) => { setAssets({ ...assets, [key]: a }); set(key, a?.id ?? null); }} /></Field>;
  return <div><PageHeader title="Brand Kit" subtitle="Your logo, colors, tone and defaults. Writing and thumbnail tools use the kit you choose." actions={<Button variant="primary" icon={<Plus className="size-3.5" />} onClick={create}>New kit</Button>} />
    {kits.isLoading ? <Spinner /> : !kits.data?.length ? <Card><EmptyState title="No brand kit yet" body="Create one to keep your tone, colors and logo consistent." action={<Button variant="primary" onClick={create}>Create brand kit</Button>} /></Card> :
      <div className="grid gap-6 lg:grid-cols-[220px_1fr]"><div className="space-y-1">{kits.data.map((k) => <button key={k.id} onClick={() => setId(k.id)} className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-[13.5px] ${id === k.id ? "bg-accent/10 font-medium text-accent" : "hover:bg-subtle"}`}>{k.name}{k.active && <Badge tone="good">Active</Badge>}</button>)}</div>
        {f && <Card className="space-y-5 p-6"><div className="grid gap-4 md:grid-cols-2"><Field label="Kit name"><Input value={f.name} onChange={(e) => set("name", e.target.value)} /></Field><Field label="Channel / brand name"><Input value={f.channel_name} onChange={(e) => set("channel_name", e.target.value)} /></Field></div>
          <Field label="About"><Textarea rows={3} value={f.description} onChange={(e) => set("description", e.target.value)} placeholder="What your channel is about" /></Field>
          <div className="grid gap-4 md:grid-cols-2"><Field label="Writing tone" hint="Sent to the writing model with every brief."><Input value={f.tone} onChange={(e) => set("tone", e.target.value)} placeholder="warm, direct, a little funny" /></Field><Field label="Audience"><Input value={f.audience} onChange={(e) => set("audience", e.target.value)} /></Field></div>
          <Field label="Colors"><div className="flex flex-wrap items-center gap-2">{f.colors.map((c: string, i: number) => <div key={i} className="flex items-center gap-1 rounded-lg hairline p-1"><input type="color" value={c} className="size-7 cursor-pointer rounded border-0 bg-transparent" onChange={(e) => set("colors", f.colors.map((x: string, j: number) => (j === i ? e.target.value : x)))} /><button className="px-1 text-muted hover:text-bad" onClick={() => set("colors", f.colors.filter((_: any, j: number) => j !== i))}>×</button></div>)}<Button size="sm" onClick={() => set("colors", [...f.colors, "#888888"])}>Add color</Button></div></Field>
          <div className="grid gap-4 md:grid-cols-2"><Field label="Fonts" hint="Comma-separated names, used as suggestions in the thumbnail editor."><Input value={f.fonts.join(", ")} onChange={(e) => set("fonts", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} /></Field>
            <Field label="Preferred hashtags" hint="Comma-separated."><Input value={f.hashtags.join(", ")} onChange={(e) => set("hashtags", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} /></Field></div>
          <div className="grid gap-4 md:grid-cols-2">{asset("logo_asset_id", "Logo", ["image"])}{asset("profile_asset_id", "Profile picture", ["image"])}{asset("intro_asset_id", "Intro clip", ["video"])}{asset("outro_asset_id", "Outro clip", ["video"])}</div>
          <div className="flex gap-2 border-t pt-4"><Button variant="primary" icon={<Check className="size-3.5" />} onClick={save}>Save</Button>{!f.active && <Button onClick={async () => { await api.post(`/brand/${id}/activate`); qc.invalidateQueries({ queryKey: ["brand"] }); }}>Make active</Button>}<div className="flex-1" /><Button variant="danger" icon={<Trash2 className="size-3.5" />} onClick={async () => { if (confirm("Delete this brand kit?")) { await api.del(`/brand/${id}`); setId(null); qc.invalidateQueries({ queryKey: ["brand"] }); } }}>Delete</Button></div></Card>}
        {f && <BrandCheck kitId={id!} />}</div>}</div>;
}

function BrandCheck({ kitId }: { kitId: number }) {
  const [a, setA] = useState<any>(null); const [r, setR] = useState<any>(null); const [busy, setBusy] = useState(false); const toast = useApp((s) => s.toast);
  const run = async () => { setBusy(true); setR(null); try { setR(await api.post(`/brand/${kitId}/check`, { asset_id: a.id })); } catch (e: any) { toast(e.message, "bad"); } setBusy(false); };
  return <Card className="mt-6 space-y-4 p-6"><div className="flex items-center gap-2"><ShieldCheck className="size-5 text-accent" /><h3 className="font-semibold">Check an export against this kit</h3></div>
    <p className="text-[13px] text-muted">Pick a thumbnail, image or video. We check brand colors, whether your logo appears, aspect ratio and (for video) loudness. Checks are automatic and approximate.</p>
    <div className="flex items-end gap-3"><div className="w-72"><AssetField kinds={["image", "video"]} value={a} onChange={(x) => { setA(x); setR(null); }} /></div><Button variant="primary" disabled={!a} loading={busy} onClick={run}>Check</Button></div>
    {r && <div className="space-y-2"><div className="text-[13px] font-medium">{r.passed} of {r.total} checks passed</div>{r.checks.map((c: any) => <div key={c.id} className="flex gap-3 rounded-lg bg-subtle p-3 text-[13px]"><span className={`mt-0.5 size-2 shrink-0 rounded-full ${c.ok === null ? "bg-faint" : c.ok ? "bg-good" : "bg-warn"}`} /><div className="min-w-0 flex-1"><div className="font-medium">{c.label}{c.ok === null ? " — not checked" : ""}</div><p className="text-muted">{c.detail}</p>{c.fix && <p className="mt-0.5 text-warn">Fix: {c.fix}</p>}{c.palette && <div className="mt-1.5 flex gap-1">{c.palette.map((h: string) => <span key={h} className="size-5 rounded hairline" style={{ background: h }} title={h} />)}</div>}</div></div>)}</div>}</Card>;
}
