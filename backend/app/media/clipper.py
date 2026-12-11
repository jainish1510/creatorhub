"""Highlight detection. Scores are transparent heuristics (optionally blended with a local LLM rating).
They are NOT predictions of views or virality."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

HOOK_WORDS = {"how", "why", "what", "secret", "never", "stop", "mistake", "truth", "biggest", "best", "worst", "free", "nobody", "everyone", "imagine", "listen", "watch", "here's", "this"}
WEAK_START = {"and", "but", "so", "because", "which", "or", "then", "also"}


def build_sentences(segments: list[dict]) -> list[dict]:
    """Group transcript segments/words into sentences with timestamps."""
    words = [w for s in segments for w in (s.get("words") or [])]
    if not words:
        return [{"start": s["start"], "end": s["end"], "text": s["text"].strip()} for s in segments if s.get("text", "").strip()]
    sents, cur = [], []
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > 0.8):
            sents.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.!?]$", w["word"].strip()):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    return [{"start": c[0]["start"], "end": c[-1]["end"], "text": " ".join(x["word"].strip() for x in c).strip()} for c in sents]


def candidates(sents: list[dict], min_d: float, max_d: float) -> list[dict]:
    out = []
    for i in range(len(sents)):
        for j in range(i, len(sents)):
            d = sents[j]["end"] - sents[i]["start"]
            if d > max_d:
                break
            if d >= min_d:
                out.append({"start": sents[i]["start"], "end": sents[j]["end"], "sents": sents[i:j + 1]})
    return out


def _clamp(x: float, lo=0.0, hi=1.0) -> float:
    return max(lo, min(hi, x))


def score(w: dict, energy: list[float], energy_window: float, scene_times: list[float], global_energy: float) -> dict:
    dur = w["end"] - w["start"]
    text = " ".join(s["text"] for s in w["sents"])
    words = text.split()
    wps = len(words) / dur if dur else 0
    gaps = sum(max(0, b["start"] - a["end"]) for a, b in zip(w["sents"], w["sents"][1:]))
    first = w["sents"][0]["text"].strip()
    f_hook = 0.0
    low = first.lower()
    if "?" in first:
        f_hook += 0.5
    if any(k in re.findall(r"[a-z']+", low)[:8] for k in HOOK_WORDS):
        f_hook += 0.3
    if re.search(r"\d", first):
        f_hook += 0.2
    f_pace = _clamp(1 - abs(wps - 2.8) / 2.8)
    f_pause = _clamp(1 - (gaps / dur) * 4) if dur else 0
    i0, i1 = int(w["start"] / energy_window), max(int(w["start"] / energy_window) + 1, int(w["end"] / energy_window))
    seg = energy[i0:i1] or [0]
    f_energy = _clamp((sum(seg) / len(seg)) / (global_energy * 1.6)) if global_energy else 0.0
    f_emph = _clamp((text.count("!") * 0.3 + text.count("?") * 0.2))
    starts_ok = 0.0 if first.split()[0].lower().strip(",") in WEAK_START else 1.0
    ends_ok = 1.0 if re.search(r"[.!?]$", w["sents"][-1]["text"].strip()) else 0.4
    f_complete = (starts_ok + ends_ok) / 2
    cuts = sum(1 for t in scene_times if w["start"] <= t <= w["end"])
    f_scene = _clamp(1 - abs(cuts / max(dur, 1) * 10 - 1.5) / 3)
    factors = {"hook": (f_hook, 0.22), "pace": (f_pace, 0.14), "few_pauses": (f_pause, 0.10), "audio_energy": (f_energy, 0.16), "emphasis": (f_emph, 0.08), "self_contained": (f_complete, 0.22), "visual_variety": (f_scene, 0.08)}
    total = sum(v * wt for v, wt in factors.values()) * 100
    return {"score": round(total, 1), "factors": {k: round(v, 2) for k, (v, _) in factors.items()}, "text": text, "words_per_sec": round(wps, 2)}


def select(scored: list[dict], n: int, min_gap: float = 2.0) -> list[dict]:
    chosen: list[dict] = []
    for c in sorted(scored, key=lambda x: -x["final"]):
        if all(c["end"] + min_gap <= o["start"] or c["start"] >= o["end"] + min_gap for o in chosen):
            chosen.append(c)
        if len(chosen) >= n:
            break
    return sorted(chosen, key=lambda x: x["start"])


def analyze(segments: list[dict], *, n: int, min_d: float, max_d: float, energy: list[float], energy_window: float, scene_times: list[float],
            llm_rate: Callable[[list[dict]], dict[int, dict]] | None = None, shortlist: int = 12) -> dict:
    sents = build_sentences(segments)
    wins = candidates(sents, min_d, max_d)
    gl = (sum(energy) / len(energy)) if energy else 0.0
    scored = []
    for w in wins:
        s = score(w, energy, energy_window, scene_times, gl)
        scored.append({"start": round(w["start"], 2), "end": round(w["end"], 2), "heuristic": s["score"], "factors": s["factors"], "text": s["text"], "final": s["score"]})
    llm_used = False
    if llm_rate and scored:
        top = sorted(scored, key=lambda x: -x["heuristic"])[:shortlist]
        ratings = llm_rate(top)
        if ratings:
            llm_used = True
            for i, t in enumerate(top):
                r = ratings.get(i)
                if r:
                    t["llm_score"], t["reason"], t["title"] = r["score"], r.get("reason", ""), r.get("title", "")
                    t["final"] = round(0.6 * t["heuristic"] + 0.4 * r["score"] * 10, 1)
            for t in scored:
                if "llm_score" not in t:
                    t["final"] = round(t["heuristic"] * 0.6, 1)  # unrated candidates cannot beat rated ones
    picks = select(scored, n)
    return {"clips": picks, "llm_used": llm_used, "n_candidates": len(scored),
            "disclaimer": "Highlight scores are heuristic estimates of how self-contained and engaging a passage is. They do not predict views or virality."}


def suggest_focus_x(video: Path, start: float, end: float, samples: int = 6) -> float | None:
    import cv2

    from .imageops import detect_faces_x

    cap = cv2.VideoCapture(str(video))
    frames = []
    try:
        for i in range(samples):
            t = start + (end - start) * (i + 0.5) / samples
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, fr = cap.read()
            if ok:
                frames.append(fr)
    finally:
        cap.release()
    return detect_faces_x(frames) if frames else None
