import { describe, expect, it } from "vitest";
import * as T from "@/lib/timeline";

const A = { id: 1, name: "a.mp4", duration: 20, width: 1920, height: 1080 };
const B = { id: 2, name: "b.mp4", duration: 10, width: 1280, height: 720 };
const doc = (): T.Doc => ({ ...T.emptyDoc(), v: [T.newV(A, 0, 10), T.newV(B, 2, 6)] });

describe("layout", () => {
  it("places pieces back to back and respects speed", () => {
    const d = doc(); d.v[1].speed = 2;
    const L = T.layout(d.v);
    expect(L[0]).toMatchObject({ t0: 0, t1: 10 }); expect(L[1]).toMatchObject({ t0: 10, t1: 12 });
    expect(T.total(d)).toBe(12);
  });
  it("is empty-safe", () => { expect(T.total(T.emptyDoc())).toBe(0); expect(T.at(T.emptyDoc(), 3)).toBeNull(); });
  it("finds the piece under a time and keeps the end of the last piece", () => {
    const d = doc();
    expect(T.at(d, 9.99)!.clip.asset.id).toBe(1); expect(T.at(d, 10)!.clip.asset.id).toBe(2); expect(T.at(d, 99)!.clip.asset.id).toBe(2);
  });
});

describe("split / trim / move", () => {
  it("splits at a source time that accounts for speed", () => {
    const d = doc(); d.v[1].speed = 2; // timeline 10..12 is source 2..6
    const { doc: n, newId } = T.splitV(d, 11);
    expect(newId).not.toBeNull(); expect(n.v).toHaveLength(3);
    expect(n.v[1].end).toBe(4); expect(n.v[2].start).toBe(4); expect(T.total(n)).toBeCloseTo(T.total(d), 6);
  });
  it("refuses to split at the edges", () => {
    const d = doc();
    for (const t of [0, 0.05, 10, 9.95, 14, 13.95, -3, 500]) expect(T.splitV(d, t).newId).toBeNull();
  });
  it("trims within the source file and never below the minimum length", () => {
    const d = doc();
    expect(T.trimV(d, d.v[0].id, "end", 999).v[0].end).toBe(20);          // cannot run past the source file
    expect(T.trimV(d, d.v[0].id, "end", -5).v[0].end).toBeCloseTo(T.MIN_LEN, 5);
    expect(T.trimV(d, d.v[0].id, "start", 99).v[0].start).toBeCloseTo(10 - T.MIN_LEN, 5);
    expect(T.trimV(d, d.v[0].id, "start", -4).v[0].start).toBe(0);
  });
  it("reorders and clamps the target index", () => {
    const d = doc();
    expect(T.moveV(d, d.v[0].id, 1).v.map((c) => c.asset.id)).toEqual([2, 1]);
    expect(T.moveV(d, d.v[0].id, 99).v.map((c) => c.asset.id)).toEqual([2, 1]);
    expect(T.moveV(d, d.v[1].id, -9).v.map((c) => c.asset.id)).toEqual([2, 1]);
    expect(T.moveV(d, 12345, 0)).toBe(d);
  });
  it("computes the drop slot from the dragged centre", () => {
    const d = doc(); const first = d.v[0].id;
    expect(T.dropIndex(d, first, 1)).toBe(0); expect(T.dropIndex(d, first, 3)).toBe(1);
  });
});

describe("sounds", () => {
  const s = () => ({ ...doc(), s: [T.newS(A, 4, 0, 1, 5)] });
  it("splits a sound in place without changing what plays", () => {
    const d = s(); const { doc: n } = T.splitS(d, d.s[0].id, 6);
    expect(n.s).toHaveLength(2); expect(n.s[0].end).toBe(3); expect(n.s[1]).toMatchObject({ start: 3, at: 6 });
  });
  it("left-edge trim keeps the sound anchored on the timeline", () => {
    const d = s(); const n = T.trimS(d, d.s[0].id, "start", 5);
    expect(n.s[0]).toMatchObject({ start: 2, at: 5, end: 5 });
    expect(T.trimS(d, d.s[0].id, "start", -50).s[0]).toMatchObject({ start: 0, at: 3 });   // cannot reveal audio before the file starts
  });
  it("never goes before time zero", () => { const d = s(); expect(T.patchS(d, d.s[0].id, { at: -9 }).s[0].at).toBe(0); });
  it("music lane defaults to quiet and ducked", () => { expect(T.newS(A, 0, 1).volume).toBeLessThan(0.5); expect(T.newS(A, 0, 1).duck).toBe(true); expect(T.newS(A, 0, 0).duck).toBe(false); });
});

describe("snapping", () => {
  it("snaps to the nearest point within the threshold only", () => {
    expect(T.snap(9.93, [0, 10, 12], 0.15)).toBe(10); expect(T.snap(9.5, [0, 10, 12], 0.15)).toBe(9.5); expect(T.snap(5, [], 1)).toBe(5);
  });
  it("collects edges of other items but not the dragged one", () => {
    const d = { ...doc(), s: [T.newS(A, 3, 0, 0, 2)] };
    const pts = T.snapPoints(d, { kind: "s", id: d.s[0].id }, 7);
    expect(pts).toContain(10); expect(pts).toContain(7); expect(pts).not.toContain(5); expect(pts).not.toContain(3);
  });
});

describe("captions follow edits", () => {
  const tr = { 1: [{ start: 0, end: 4, text: "hello big world", words: [{ word: "hello", start: 0, end: 1 }, { word: " big", start: 1, end: 2 }, { word: " world", start: 2, end: 4 }] }, { start: 12, end: 14, text: "gone" }] };
  it("keeps only speech inside the kept range and shifts it to the timeline", () => {
    const d = { ...T.emptyDoc(), v: [T.newV(B, 0, 3), T.newV(A, 2, 5)] };
    const cues = T.remapCues({ ...tr, 2: [{ start: 1, end: 2, text: "in b" }] }, d.v);
    expect(cues.map((c) => c.text)).toEqual(["in b", "world"]);   // "hello" and "big" end before the cut: partial segment is rebuilt from the words kept
    expect(cues[0]).toMatchObject({ start: 1, end: 2 }); expect(cues[1].start).toBe(3);   // 3 s of piece one + (2-2)
    expect(cues.every((c) => c.text !== "gone")).toBe(true);
  });
  it("follows speed changes and reordering", () => {
    const v = [T.newV(A, 0, 4)]; v[0].speed = 2;
    expect(T.remapCues(tr, v)[0]).toMatchObject({ start: 0, end: 2 });
    const d = { ...T.emptyDoc(), v: [T.newV(B, 0, 1), T.newV(A, 0, 4)] };
    expect(T.remapCues(tr, T.moveV(d, d.v[1].id, 0).v)[0].start).toBe(0);
  });
  it("drops slivers shorter than 0.15 s and handles missing transcripts", () => {
    expect(T.remapCues({ 1: [{ start: 3.9, end: 4, text: "x" }] }, [T.newV(A, 0, 4)])).toEqual([]);
    expect(T.remapCues({}, [T.newV(A, 0, 4)])).toEqual([]);
  });
  it("writes valid SRT", () => {
    expect(T.srt([{ start: 3661.5, end: 3662, text: "hi" }])).toBe("1\n01:01:01,500 --> 01:01:02,000\nhi\n");
  });
});

describe("markers and chapters", () => {
  it("formats YouTube chapters and always starts at 0:00", () => {
    expect(T.chapters([{ id: 1, t: 75, label: "B" }, { id: 2, t: 0, label: "A" }])).toBe("0:00 A\n1:15 B");
    expect(T.chapters([{ id: 1, t: 30, label: "Only" }])).toBe("0:00 Intro\n0:30 Only");
    expect(T.chapters([{ id: 1, t: 3725, label: "Late" }])).toContain("1:02:05 Late");
    expect(T.chapters([])).toBe("");
  });
});

describe("crop", () => {
  it("centres the largest crop of an aspect ratio", () => {
    const c = T.cropForAspect(9 / 16, 1920, 1080);
    expect(c.h).toBe(1); expect(c.w).toBeCloseTo(0.3164, 3); expect(c.x).toBeCloseTo((1 - c.w) / 2, 3);
    expect(T.cropForAspect(1, 1000, 2000)).toMatchObject({ x: 0, w: 1, h: 0.5, y: 0.25 });
    expect(T.cropForAspect(16 / 9, 1920, 1080)).toEqual({ x: 0, y: 0, w: 1, h: 1 });
  });
  it("keeps any rectangle inside the frame", () => {
    for (const c of [{ x: 0.9, y: 0.9, w: 0.5, h: 0.5 }, { x: -1, y: -1, w: 2, h: 0 }, { x: 0.5, y: 0.5, w: 1, h: 1 }]) {
      const k = T.clampCrop(c); expect(k.x).toBeGreaterThanOrEqual(0); expect(k.y).toBeGreaterThanOrEqual(0); expect(k.x + k.w).toBeLessThanOrEqual(1.0001); expect(k.y + k.h).toBeLessThanOrEqual(1.0001); expect(k.w).toBeGreaterThanOrEqual(0.05);
    }
  });
});

describe("export", () => {
  it("builds an EDL with sounds, crops and captions, and omits no-op crops", () => {
    const d = { ...doc(), s: [T.newS(A, 1, 1, 0, 5)], cues: [{ id: 1, start: 0, end: 1, text: "hi" }] };
    d.v[0].crop = { x: 0.25, y: 0, w: 0.5, h: 1 }; d.v[1].crop = { x: 0, y: 0, w: 1, h: 1 };
    const e = T.toEdl(d, { crf: "21", resolution: "720p" }, { style: "bold", burn: true });
    expect(e.clips[0].crop).toEqual({ x: 0.25, y: 0, w: 0.5, h: 1 }); expect(e.clips[1].crop).toBeNull();
    expect(e.sounds[0]).toMatchObject({ asset_id: 1, at: 1, duck: true }); expect(e.subtitles?.style).toBe("bold"); expect(e.crf).toBe(21);
    expect(T.toEdl(d, { crf: 21 }, { style: "x", burn: false }).subtitles).toBeNull();
    expect(T.toEdl({ ...d, cues: [] }, { crf: 21 }, { style: "x", burn: true }).subtitles).toBeNull();
  });
  it("validates", () => {
    expect(T.validate(T.emptyDoc())).toMatch(/Add a video/); expect(T.validate(doc())).toBeNull();
    expect(T.validate({ ...doc(), v: Array.from({ length: 61 }, () => T.newV(A, 0, 1)) })).toMatch(/60/);
  });
});

describe("sliceDoc (preview window)", () => {
  it("cuts video, sound and captions to the window and rebases to zero", () => {
    const d = { ...doc(), s: [T.newS(A, 8, 0, 0, 6)], cues: [{ id: 1, start: 9, end: 12, text: "x" }, { id: 2, start: 0, end: 1, text: "out" }] };
    const w = T.sliceDoc(d, 8, 12);                     // piece 1 8..10, piece 2 10..12 (source 2..4)
    expect(w.v.map((c) => [c.asset.id, c.start, c.end])).toEqual([[1, 8, 10], [2, 2, 4]]);
    expect(T.total(w)).toBe(4);
    expect(w.s[0]).toMatchObject({ at: 0, start: 0, end: 4 });
    expect(w.cues).toHaveLength(1); expect(w.cues[0]).toMatchObject({ start: 1, end: 4 });
  });
  it("returns nothing for a window outside the timeline", () => { const w = T.sliceDoc(doc(), 100, 105); expect(w.v).toEqual([]); expect(T.validate(w)).toMatch(/Add a video/); });
  it("keeps fades only at real piece edges", () => {
    const d = doc(); d.v[0].fadeIn = 1; d.v[0].fadeOut = 1;
    const w = T.sliceDoc(d, 0, 5); expect(w.v[0]).toMatchObject({ fadeIn: 1, fadeOut: 0 });
  });
});
