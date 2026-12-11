"""Deterministic, model-free tools. Everything here is rule-based and labelled as such in the UI."""
from __future__ import annotations

import colorsys
import math
import re
from collections import Counter
from math import gcd

from ..core.errors import AppError
from ..media import subtitles as S

STOP = set("a an the and or but if then so of to in on at for with without from by is are was were be been being it its this that these those i you he she we they me my your our their as not no do does did have has had will would can could should just very really about into out up down over under more most than too also what when where who how why which there here".split())
COMMON_RATIOS = {(16, 9): "Widescreen (YouTube, TV)", (9, 16): "Vertical (Shorts, Reels, TikTok)", (1, 1): "Square", (4, 5): "Instagram portrait", (4, 3): "Classic 4:3", (21, 9): "Ultrawide", (3, 2): "Photo 3:2", (2, 3): "Photo portrait"}


def aspect_ratio(width: float, height: float, target_width: float | None = None, target_height: float | None = None) -> dict:
    if width <= 0 or height <= 0:
        raise AppError("Width and height must be positive", 400)
    w, h = int(width), int(height)
    g = gcd(w, h)
    rw, rh = w // g, h // g
    out = {"ratio": f"{rw}:{rh}", "decimal": round(w / h, 4), "name": COMMON_RATIOS.get((rw, rh), "Custom ratio")}
    if target_width:
        out["scaled"] = {"width": int(target_width), "height": round(target_width * h / w)}
    elif target_height:
        out["scaled"] = {"width": round(target_height * w / h), "height": int(target_height)}
    return out


def _syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and not w.endswith("le") and n > 1:
        n -= 1
    return max(1, n)


def readability(text: str, wpm: int = 150) -> dict:
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s.strip()]
    words = re.findall(r"[A-Za-z']+", text)
    if not words:
        raise AppError("Enter some text first", 400)
    syl = sum(_syllables(w) for w in words)
    ws, ss = len(words), max(1, len(sents))
    fre = 206.835 - 1.015 * (ws / ss) - 84.6 * (syl / ws)
    fk = 0.39 * (ws / ss) + 11.8 * (syl / ws) - 15.59
    long_s = [s for s in sents if len(s.split()) > 25]
    label = "Very easy" if fre >= 80 else "Easy" if fre >= 70 else "Fairly easy" if fre >= 60 else "Standard" if fre >= 50 else "Fairly difficult" if fre >= 30 else "Difficult"
    return {"words": ws, "sentences": len(sents), "avg_sentence_words": round(ws / ss, 1), "flesch_reading_ease": round(fre, 1), "grade_level": round(max(0, fk), 1), "label": label,
            "speaking_time_seconds": round(ws / wpm * 60), "reading_time_seconds": round(ws / 238 * 60), "long_sentences": long_s[:5],
            "tips": (["Several sentences run past 25 words; split them for spoken delivery."] if long_s else []) + (["Aim for shorter words for a wider audience."] if fre < 50 else [])}


def repetition(text: str, min_count: int = 2) -> dict:
    words = [w for w in re.findall(r"[a-z']+", text.lower())]
    if len(words) < 5:
        raise AppError("Enter more text to analyse", 400)
    content = [w for w in words if w not in STOP and len(w) > 2]
    top_words = [(w, c) for w, c in Counter(content).most_common(15) if c >= min_count]
    tri = Counter(" ".join(words[i:i + 3]) for i in range(len(words) - 2))
    phrases = [(p, c) for p, c in tri.most_common(30) if c >= min_count and not all(t in STOP for t in p.split())][:12]
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    starts = Counter(" ".join(s.lower().split()[:2]) for s in sents if len(s.split()) > 2)
    return {"total_words": len(words), "repeated_words": [{"word": w, "count": c} for w, c in top_words], "repeated_phrases": [{"phrase": p, "count": c} for p, c in phrases],
            "repeated_openers": [{"opener": p, "count": c} for p, c in starts.most_common(5) if c >= 2]}


def shingles(text: str, n: int = 5) -> set[str]:
    w = re.findall(r"[a-z0-9']+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def similarity(text: str, corpus: list[tuple[str, str]], n: int = 5) -> dict:
    """Internal overlap against the user's own saved content. Not a web plagiarism check."""
    a = shingles(text, n)
    if not a:
        raise AppError("Enter at least a few sentences", 400)
    hits = []
    for name, other in corpus:
        b = shingles(other, n)
        if not b:
            continue
        inter = len(a & b)
        if inter:
            hits.append({"source": name, "overlap_pct": round(100 * inter / len(a), 1), "shared_phrases": sorted(a & b)[:3]})
    hits.sort(key=lambda h: -h["overlap_pct"])
    return {"matches": hits[:10], "checked_items": len(corpus), "disclaimer": "This compares your text only with content saved inside Creator Hub. It cannot detect copying from the internet."}


def format_subtitles(text: str, filename: str, fmt: str, max_chars: int, max_lines: int, min_dur: float, offset: float) -> dict:
    cues = S.parse(text, filename)
    if not cues:
        raise AppError("No subtitle cues found in that text", 400)
    out = S.reflow(cues, max_chars, max_lines, min_dur, offset)
    return {"cues": len(out), "output": S.to_vtt(out) if fmt == "vtt" else S.to_srt(out)}


def text_to_subtitles(text: str, duration: float | None, wpm: int, fmt: str, max_chars: int) -> dict:
    cues = S.text_to_cues(text, duration, wpm, max_chars)
    if not cues:
        raise AppError("Enter some text", 400)
    return {"cues": len(cues), "output": S.to_vtt(cues) if fmt == "vtt" else S.to_srt(cues), "note": "Timing is estimated from text length. Use Subtitle sync in Audio Studio for audio-accurate timing."}


def _hex(r: float, g: float, b: float) -> str:
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def harmony(base: str) -> dict:
    base = base.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", base):
        raise AppError("Enter a 6-digit hex colour, e.g. #0071e3", 400)
    r, g, b = (int(base[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, s = colorsys.rgb_to_hls(r, g, b)

    def rot(d: float, dl: float = 0) -> str:
        return _hex(*colorsys.hls_to_rgb((h + d / 360) % 1, min(1, max(0, l + dl)), s))

    def lum(c: str) -> float:
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    def contrast(a: str, b2: str) -> float:
        la, lb = sorted((lum(a), lum(b2)), reverse=True)
        return round((la + 0.05) / (lb + 0.05), 2)

    b = "#" + base.lower()
    return {"base": b, "complementary": [b, rot(180)], "analogous": [rot(-30), b, rot(30)], "triadic": [b, rot(120), rot(240)], "split_complementary": [b, rot(150), rot(210)],
            "tints": [rot(0, d) for d in (0.3, 0.15, 0, -0.15, -0.3)], "contrast_on_white": contrast(b, "#ffffff"), "contrast_on_black": contrast(b, "#000000")}


POWER = {"secret", "proven", "ultimate", "free", "instantly", "easy", "simple", "mistake", "mistakes", "never", "stop", "truth", "why", "how", "best", "worst", "beginner", "complete", "guide", "fast", "new", "exposed", "shocking", "real", "honest"}


def analyze_title(title: str, keyword: str = "") -> dict:
    t = title.strip()
    if not t:
        raise AppError("Enter a title", 400)
    words = re.findall(r"[A-Za-z0-9']+", t)
    checks, score = [], 0

    def chk(ok: bool, pts: int, good: str, bad: str):
        nonlocal score
        score += pts if ok else 0
        checks.append({"ok": ok, "message": good if ok else bad})

    n = len(t)
    chk(30 <= n <= 70, 25, f"Length {n} characters is within the typical visible range.", f"Length {n}: titles around 30–70 characters avoid truncation on most surfaces.")
    chk(bool(re.search(r"\d", t)), 10, "Contains a number.", "Consider a specific number (e.g. '5 ways').")
    chk(any(w.lower() in POWER for w in words), 15, "Uses a curiosity/clarity word.", "No curiosity or clarity word found (e.g. how, why, mistake, guide).")
    chk(t.endswith("?") or t.split()[0].lower() in {"how", "why", "what", "when", "can", "should", "is"}, 10, "Framed as a question/how-to.", "A question or how-to framing can clarify the promise.")
    caps = sum(1 for w in words if w.isupper() and len(w) > 2)
    chk(caps <= 1, 10, "No excessive ALL-CAPS.", "Several ALL-CAPS words can read as spammy.")
    if keyword:
        chk(keyword.lower() in t.lower(), 20, "Contains your target keyword.", "Target keyword is missing from the title.")
        chk(t.lower().find(keyword.lower()) in range(0, 30), 10, "Keyword appears early.", "Move the keyword closer to the start.")
    else:
        score += 20
    return {"title": t, "length": n, "words": len(words), "rule_score": min(100, score), "checks": checks, "label": "rule-based",
            "disclaimer": "A rule-based checklist score. It is not a prediction of views or click-through rate."}


def analyze_hook(text: str) -> dict:
    first = re.split(r"(?<=[.!?])\s+|\n", text.strip())[0] if text.strip() else ""
    if not first:
        raise AppError("Enter the opening line", 400)
    w = first.split()
    checks = [
        {"ok": len(w) <= 20, "message": f"{len(w)} words in the first sentence" + (" (good for a spoken hook)" if len(w) <= 20 else " (try under 20)")},
        {"ok": "?" in first or bool(re.search(r"\d", first)) or any(x in first.lower() for x in ("never", "stop", "secret", "mistake", "why", "how")), "message": "Has a curiosity trigger (question, number or tension word)"},
        {"ok": not re.match(r"(hey|hi|hello|what's up|welcome)\b", first.lower()), "message": "Starts with the value, not a greeting"},
        {"ok": not any(x in first.lower() for x in ("in this video", "today i", "today we")), "message": "Avoids a slow 'in this video' opener"},
    ]
    return {"first_line": first, "checks": checks, "label": "rule-based", "passed": sum(c["ok"] for c in checks), "total": len(checks)}


def organize_keywords(raw: str) -> dict:
    kws = sorted({k.strip().lower() for k in re.split(r"[\n,;]+", raw) if k.strip()})
    if not kws:
        raise AppError("Paste some keywords", 400)
    tok = {k: [t for t in re.findall(r"[a-z0-9]+", k) if t not in STOP] for k in kws}
    freq = Counter(t for ts in tok.values() for t in set(ts))
    groups: dict[str, list[str]] = {}
    for k in kws:
        best = max(tok[k], key=lambda t: (freq[t], len(t)), default=k)
        groups.setdefault(best if freq[best] > 1 else "(ungrouped)", []).append(k)
    return {"groups": [{"head_term": g, "keywords": v} for g, v in sorted(groups.items(), key=lambda x: (x[0] == "(ungrouped)", -len(x[1])))], "total": len(kws)}


def suggest_hashtags(text: str, n: int = 12) -> dict:
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 3]
    top = [w for w, _ in Counter(words).most_common(n)]
    return {"hashtags": ["#" + w for w in top], "label": "rule-based", "note": "Frequency-based from your text. Use the LLM hashtag generator for creative suggestions."}


def import_analytics(csv_text: str) -> dict:
    import csv
    import io

    rd = csv.DictReader(io.StringIO(csv_text))
    rows = [dict(r) for r in rd][:5000]
    if not rd.fieldnames or not rows:
        raise AppError("Could not read any rows. Export a CSV with a header row from your platform.", 400)
    return {"columns": list(rd.fieldnames), "rows": rows}


def caption_quality(text: str, max_cps: float = 17, max_chars: int = 42, max_lines: int = 2) -> dict:
    """Readability checks for subtitles (reading speed, line length, duration, overlaps)."""
    cues = S.parse(text, "x.srt")
    if not cues:
        raise AppError("No subtitle cues found. Paste SRT or VTT content.", 400)
    issues = []
    for i, c in enumerate(cues):
        d = c["end"] - c["start"]
        body = c["text"].strip()
        lines = body.split("\n")
        cps = len(body.replace("\n", " ")) / d if d > 0 else 999
        if cps > max_cps:
            issues.append({"cue": i + 1, "start": c["start"], "type": "reading_speed", "message": f"{cps:.0f} characters/second is fast to read (aim for {max_cps:g} or less). Shorten it or show it longer."})
        if any(len(l) > max_chars for l in lines):
            issues.append({"cue": i + 1, "start": c["start"], "type": "line_length", "message": f"A line is over {max_chars} characters."})
        if len(lines) > max_lines:
            issues.append({"cue": i + 1, "start": c["start"], "type": "lines", "message": f"{len(lines)} lines; {max_lines} is easier to read."})
        if d < 1.0:
            issues.append({"cue": i + 1, "start": c["start"], "type": "too_short", "message": f"On screen for only {d:.1f}s."})
        if d > 7.0:
            issues.append({"cue": i + 1, "start": c["start"], "type": "too_long", "message": f"On screen for {d:.1f}s; consider splitting."})
        if i and c["start"] < cues[i - 1]["end"] - 0.01:
            issues.append({"cue": i + 1, "start": c["start"], "type": "overlap", "message": "Overlaps the previous cue."})
    total = sum(c["end"] - c["start"] for c in cues) or 1
    chars = sum(len(c["text"].replace("\n", " ")) for c in cues)
    return {"cues": len(cues), "average_cps": round(chars / total, 1), "issues": issues, "issue_count": len(issues), "passed": not issues,
            "note": "Guidelines are common accessibility rules of thumb, not a certification."}
