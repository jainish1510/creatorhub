import { Scissors, Undo2 } from "lucide-react";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { AssetField, JobStatus, Player, ResultAssets } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, Switch } from "@/components/ui";
import { api, assetUrl } from "@/lib/api";
import { cn, dur } from "@/lib/format";
import { useStartJob } from "@/lib/hooks";
import { fillerIndexes, keepRanges, wordsFrom, type Word } from "@/lib/textedit";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

/** Edit a video by editing its transcript: delete words, and the matching video is cut. */
export default function TextEdit() {
  const [video, setVideo] = useState<Asset | null>(null); const [tr, setTr] = useState<Asset | null>(null); const [words, setWords] = useState<Word[]>([]); const [deleted, setDeleted] = useState<Set<number>>(new Set()); const [anchor, setAnchor] = useState<number | null>(null); const [sel, setSel] = useState<[number, number] | null>(null);
  const [trimPauses, setTrimPauses] = useState(false); const [maxPause, setMaxPause] = useState(0.6); const [name, setName] = useState("text_edit"); const vref = useRef<HTMLVideoElement>(null); const [now, setNow] = useState(0); const toast = useApp((s) => s.toast); const job = useStartJob("/video/render");
  const [past, setPast] = useState<Set<number>[]>([]);
  useEffect(() => { if (!tr) { setWords([]); return; } (async () => {
    try { const t = await api.get<any>(`/assets/${tr.id}/text`); let segs: any[];
      if (tr.kind === "subtitle") segs = (await api.post<any>("/subtitles/parse", { content: t.content, filename: tr.name })).cues; else { const d = JSON.parse(t.content); segs = d.segments ?? d; }
      setWords(wordsFrom(segs)); setDeleted(new Set()); setPast([]); setSel(null);
    } catch (e: any) { toast("Couldn’t read that transcript: " + e.message, "bad"); } })(); }, [tr?.id]);
  useEffect(() => { const v = vref.current; if (!v) return; const h = () => setNow(v.currentTime); v.addEventListener("timeupdate", h); return () => v.removeEventListener("timeupdate", h); }, [video?.id]);
  const change = (n: Set<number>) => { setPast((p) => [...p.slice(-50), deleted]); setDeleted(n); };
  const ranges = useMemo(() => keepRanges(words, deleted, trimPauses ? maxPause : Infinity), [words, deleted, trimPauses, maxPause]);
  const kept = ranges.reduce((s, [a, b]) => s + b - a, 0); const original = words.length ? words[words.length - 1].end : 0; const estimated = words.some((w) => w.est);
  const pick = (i: number, shift: boolean) => { if (shift && anchor != null) setSel([Math.min(anchor, i), Math.max(anchor, i)]); else { setAnchor(i); setSel([i, i]); } const v = vref.current; if (v) v.currentTime = words[i].start; };
  const inSel = (i: number) => !!sel && i >= sel[0] && i <= sel[1];
  const del = () => { if (!sel) return; const n = new Set(deleted); for (let i = sel[0]; i <= sel[1]; i++) n.add(i); change(n); setSel(null); };
  const restore = () => { if (!sel) return; const n = new Set(deleted); for (let i = sel[0]; i <= sel[1]; i++) n.delete(i); change(n); };
  const fillers = fillerIndexes(words);
  const render = () => job.start({ name, edl: { clips: ranges.map(([s, e]) => ({ asset_id: video!.id, start: s, end: Math.min(e, video!.duration ?? e) })), normalize_audio: false, crf: 21 } });
  const cur = words.findIndex((w) => now >= w.start && now < w.end);
  return <div className="grid gap-6 xl:grid-cols-[420px_1fr]"><div className="space-y-4">
    <Card className="space-y-4 p-4"><Field label="Video"><AssetField kinds={["video"]} value={video} onChange={setVideo} /></Field><Field label="Transcript" hint="Created by Transcribe in Audio Studio (word times), or an SRT/VTT (approximate word times)."><AssetField kinds={["text", "subtitle"]} value={tr} onChange={setTr} /></Field></Card>
    {video && <Player asset={video} videoRef={vref} className="max-h-[40vh]" />}</div>
    <div className="space-y-4">{!words.length ? <Card><EmptyState icon={<Scissors />} title="Edit your video like a document" body="Pick a video and its transcript. Click words and delete them — the video is cut to match. Nothing is rendered until you press Render, and your original is never changed." /></Card> : <>
      {estimated && <p className="rounded-lg bg-warn/10 p-3 text-[12.5px]">This transcript only has line timing, so word positions are estimated. Cuts may be off by up to a second. A Whisper transcript gives exact word timing.</p>}
      <div className="flex flex-wrap items-center gap-2"><Button size="sm" variant="primary" icon={<Scissors className="size-3.5" />} disabled={!sel} onClick={del}>Delete selection</Button><Button size="sm" disabled={!sel} onClick={restore}>Restore</Button><Button size="sm" disabled={!past.length} icon={<Undo2 className="size-3.5" />} onClick={() => { setDeleted(past[past.length - 1]); setPast(past.slice(0, -1)); }}>Undo</Button>
        <Button size="sm" disabled={!fillers.length} onClick={() => change(new Set([...deleted, ...fillers]))}>Remove filler words ({fillers.length})</Button><div className="flex-1" /><Badge>{dur(kept)} of {dur(original)} kept</Badge></div>
      <div className="flex flex-wrap items-center gap-4"><Switch checked={trimPauses} onChange={setTrimPauses} label="Shorten long pauses" />{trimPauses && <label className="flex items-center gap-2 text-[13px]">Longest pause <Input type="number" step="0.1" min={0.2} className="!h-8 !w-20" value={maxPause} onChange={(e) => setMaxPause(Math.max(0.2, +e.target.value))} /> s</label>}</div>
      <Card className="max-h-[52vh] overflow-y-auto p-4 text-[15px] leading-8"><p>{words.map((w, i) => <span key={i}><button onClick={(e) => pick(i, e.shiftKey)} className={cn("rounded px-0.5 transition", deleted.has(i) ? "text-faint line-through decoration-bad/70" : "hover:bg-accent/10", inSel(i) && "bg-accent/25", i === cur && !deleted.has(i) && "bg-warn/30")}>{w.text}</button>{" "}</span>)}</p></Card>
      <p className="text-[12px] text-muted">Click a word to jump there. Shift-click to select a range. {ranges.length} piece{ranges.length === 1 ? "" : "s"} will be joined{ranges.length > 60 ? " — too many (max 60). Delete larger sections or raise the pause limit." : "."}</p>
      <div className="flex items-end gap-3"><Field label="File name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field><Button variant="primary" disabled={!video || !ranges.length || ranges.length > 60 || job.running} loading={job.starting} onClick={render}>Render edit</Button></div>
      <JobStatus j={job} onRetry={render} />{job.done && <ResultAssets ids={[job.result.asset_id]} />}</>}</div></div>;
}
