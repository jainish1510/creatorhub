import { describe, expect, it } from "vitest";
import { fillerIndexes, keepRanges, wordsFrom } from "@/lib/textedit";

const W = (t: string, s: number, e: number) => ({ text: t, start: s, end: e });
describe("transcript editing", () => {
  const words = [W("So", 0, 0.3), W("um", 0.4, 0.7), W("this", 0.8, 1.1), W("works", 1.2, 1.6), W("well", 5.0, 5.4)];
  it("keeps everything when nothing is deleted", () => { expect(keepRanges(words, new Set(), Infinity, 0)).toEqual([[0, 5.4]]); });
  it("cuts a deleted word out of the timeline", () => { expect(keepRanges(words, new Set([1]), Infinity, 0)).toEqual([[0, 0.3], [0.8, 5.4]]); });
  it("finds filler words", () => { expect(fillerIndexes(words)).toEqual([1]); });
  it("shortens long pauses but not short ones", () => { expect(keepRanges(words, new Set(), 1, 0)).toEqual([[0, 2.1], [4.5, 5.4]]); });
  it("spreads cue-only transcripts evenly and flags them as estimates", () => {
    const w = wordsFrom([{ start: 10, end: 14, text: "one two three four" }]);
    expect(w.map((x) => x.start)).toEqual([10, 11, 12, 13]); expect(w.every((x) => x.est)).toBe(true);
  });
  it("uses real word times when present", () => { expect(wordsFrom([{ start: 0, end: 2, text: "hi there", words: [{ word: " hi", start: 0.1, end: 0.4 }, { word: "there", start: 0.5, end: 1 }] }]).map((x) => x.text)).toEqual(["hi", "there"]); });
});
