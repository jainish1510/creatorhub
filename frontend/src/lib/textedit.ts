export type Word = { text: string; start: number; end: number; est?: boolean };
export const FILLERS = new Set(["um", "uh", "umm", "uhh", "er", "erm", "ah", "hmm", "mm", "uh-huh"]);
const norm = (w: string) => w.toLowerCase().replace(/[^a-z'-]/g, "");

/** Flatten a Whisper transcript (or subtitle cues) into words with times. Cue-only input gets evenly spread (flagged `est`). */
export function wordsFrom(segments: { start: number; end: number; text: string; words?: { start: number; end: number; word: string }[] }[]): Word[] {
  const out: Word[] = [];
  for (const s of segments) {
    if (s.words?.length) { for (const w of s.words) out.push({ text: w.word.trim(), start: w.start, end: w.end }); continue; }
    const parts = s.text.split(/\s+/).filter(Boolean); const d = (s.end - s.start) / Math.max(1, parts.length);
    parts.forEach((t, i) => out.push({ text: t, start: s.start + i * d, end: s.start + (i + 1) * d, est: true }));
  }
  return out;
}

export const fillerIndexes = (words: Word[]) => words.flatMap((w, i) => (FILLERS.has(norm(w.text)) ? [i] : []));

/** Time ranges to keep once `deleted` words are removed. Silences longer than `maxPause` seconds are shortened to `maxPause`. */
export function keepRanges(words: Word[], deleted: Set<number>, maxPause = Infinity, pad = 0.04): [number, number][] {
  const ranges: [number, number][] = [];
  let cur: [number, number] | null = null; let prev = -1;
  words.forEach((w, i) => {
    if (deleted.has(i)) return;
    if (!cur) cur = [Math.max(0, w.start - pad), w.end + pad];
    else if (i - prev > 1) { ranges.push(cur); cur = [Math.max(0, w.start - pad), w.end + pad]; }
    else if (w.start - words[prev].end > maxPause) { cur[1] = words[prev].end + maxPause / 2; ranges.push(cur); cur = [Math.max(0, w.start - maxPause / 2), w.end + pad]; }
    else cur[1] = w.end + pad;
    prev = i;
  });
  if (cur) ranges.push(cur);
  const merged: [number, number][] = [];
  for (const r of ranges) { const l = merged[merged.length - 1]; if (l && r[0] - l[1] < 0.02) l[1] = Math.max(l[1], r[1]); else merged.push([r[0], r[1]]); }
  return merged.map(([a, b]) => [Math.round(a * 1000) / 1000, Math.round(b * 1000) / 1000]);
}
