from __future__ import annotations

import re

TS_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def _ts(s: str) -> float:
    m = TS_RE.search(s)
    if not m:
        raise ValueError(f"bad timestamp {s!r}")
    h, mi, se, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[dict]:
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("﻿", "").strip()):
        lines = [l for l in block.split("\n") if l.strip() != ""]
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        a, b = lines[idx].split("-->")[:2]
        try:
            cues.append({"start": _ts(a), "end": _ts(b.split()[0] if b.split() else b), "text": "\n".join(lines[idx + 1:]).strip()})
        except ValueError:
            continue
    return cues


def parse_vtt(text: str) -> list[dict]:
    return parse_srt(re.sub(r"^WEBVTT.*?\n", "", text.replace("﻿", ""), count=1))


def parse_ass(text: str) -> list[dict]:
    cues = []
    for line in text.splitlines():
        if line.startswith("Dialogue:"):
            parts = line.split(":", 1)[1].split(",", 9)
            if len(parts) == 10:
                try:
                    t = re.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", "\n").replace("\\n", "\n")
                    cues.append({"start": _ts(parts[1]), "end": _ts(parts[2]), "text": t.strip()})
                except ValueError:
                    pass
    return cues


def parse(text: str, filename: str = "") -> list[dict]:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in ("ass", "ssa") or "[Script Info]" in text[:200]:
        return parse_ass(text)
    if ext == "vtt" or text.lstrip("﻿").startswith("WEBVTT"):
        return parse_vtt(text)
    return parse_srt(text)


def _fmt(t: float, sep: str) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def to_srt(cues: list[dict]) -> str:
    return "\n".join(f"{i}\n{_fmt(c['start'], ',')} --> {_fmt(c['end'], ',')}\n{c['text']}\n" for i, c in enumerate(cues, 1))


def to_vtt(cues: list[dict]) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_fmt(c['start'], '.')} --> {_fmt(c['end'], '.')}\n{c['text']}\n" for c in cues)


def shift(cues: list[dict], offset: float, start: float = 0, end: float | None = None) -> list[dict]:
    """Cues re-timed so `start` becomes 0 (for clip rendering); drops cues outside the window."""
    out = []
    for c in cues:
        if c["end"] <= start or (end is not None and c["start"] >= end):
            continue
        n = dict(c)
        n["start"] = max(0.0, c["start"] - start + offset)
        n["end"] = min((end if end is not None else c["end"]) , c["end"]) - start + offset
        if "words" in c:
            n["words"] = [{**w, "start": w["start"] - start + offset, "end": w["end"] - start + offset} for w in c["words"] if w["end"] > start and (end is None or w["start"] < end)]
        if n["end"] > n["start"]:
            out.append(n)
    return out


def segment_words(words: list[dict], max_chars: int = 42, max_dur: float = 4.0, max_gap: float = 0.8) -> list[dict]:
    cues, cur = [], []

    def flush():
        if cur:
            cues.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(w["word"].strip() for w in cur).strip(), "words": list(cur)})
            cur.clear()

    for w in words:
        if cur:
            text_len = sum(len(x["word"].strip()) + 1 for x in cur) + len(w["word"].strip())
            if text_len > max_chars or w["end"] - cur[0]["start"] > max_dur or w["start"] - cur[-1]["end"] > max_gap or re.search(r"[.!?]$", cur[-1]["word"].strip()):
                flush()
        cur.append(w)
    flush()
    return cues


def text_to_cues(text: str, total_duration: float | None = None, wpm: int = 160, max_chars: int = 42, max_lines: int = 2) -> list[dict]:
    """Split plain text into timed cues. Timing is proportional to length (an approximation, not alignment)."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    chunks: list[str] = []
    for s in sentences:
        words, line = s.split(), ""
        piece: list[str] = []
        for w in words:
            if len(line) + len(w) + 1 > max_chars * max_lines and line:
                piece.append(line.strip())
                line = ""
            line += w + " "
        piece.append(line.strip())
        chunks.extend(piece)
    if not chunks:
        return []
    nat = [max(1.0, len(c.split()) / (wpm / 60)) for c in chunks]
    scale = (total_duration / sum(nat)) if total_duration else 1.0
    t, cues = 0.0, []
    for c, d in zip(chunks, nat):
        d *= scale
        cues.append({"start": round(t, 3), "end": round(t + d, 3), "text": _wrap(c, max_chars, max_lines)})
        t += d
    return cues


def _wrap(text: str, max_chars: int, max_lines: int) -> str:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return "\n".join(lines[:max_lines]) if len(lines) <= max_lines else "\n".join(lines)


def reflow(cues: list[dict], max_chars: int = 42, max_lines: int = 2, min_dur: float = 0.8, offset: float = 0.0) -> list[dict]:
    out = []
    for c in cues:
        flat = " ".join(c["text"].split())
        out.append({"start": max(0, c["start"] + offset), "end": max(c["start"] + offset + min_dur, c["end"] + offset), "text": _wrap(flat, max_chars, max_lines)})
    for a, b in zip(out, out[1:]):
        if a["end"] > b["start"]:
            a["end"] = b["start"]
    return out


STYLES = {
    "classic": {"font": "Arial", "size": 0.052, "primary": "#FFFFFF", "highlight": "#FFFFFF", "outline": "#000000", "outline_w": 0.003, "bold": False, "align": 2, "margin_v": 0.06, "box": False, "uppercase": False},
    "minimal": {"font": "Arial", "size": 0.042, "primary": "#FFFFFF", "highlight": "#FFFFFF", "outline": "#000000", "outline_w": 0.0015, "bold": False, "align": 2, "margin_v": 0.05, "box": True, "uppercase": False},
    "bold": {"font": "Arial", "size": 0.075, "primary": "#FFFFFF", "highlight": "#FFFFFF", "outline": "#000000", "outline_w": 0.006, "bold": True, "align": 5, "margin_v": 0.0, "box": False, "uppercase": True},
    "highlight": {"font": "Arial", "size": 0.07, "primary": "#FFE14D", "highlight": "#FFE14D", "outline": "#000000", "outline_w": 0.006, "bold": True, "align": 2, "margin_v": 0.2, "box": False, "uppercase": True, "karaoke": True},
}


def hex_to_ass(c: str, alpha: int = 0) -> str:
    c = c.lstrip("#")
    if len(c) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        c = "FFFFFF"
    return f"&H{alpha:02X}{c[4:6]}{c[2:4]}{c[0:2]}".upper()


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u2028\u2029]")


def ass_text(s: object) -> str:
    """Makes arbitrary text safe as the text field of one ASS Dialogue line: no control characters, no
    override blocks, newlines as ASS line breaks. Prevents a cue from injecting extra ASS lines or tags."""
    s = _CTRL.sub("", str(s)).replace("\r\n", "\n").replace("\r", "\n")
    return s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def _num(v: object, default: float, lo: float, hi: float) -> float:
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return default if f != f else max(lo, min(hi, f))  # NaN -> default


def _clean_style(st: dict) -> dict:
    """Coerces user-supplied style values to safe types and ranges (the style dict comes from the browser)."""
    base = STYLES["classic"]
    out = dict(st)
    out["size"] = _num(st.get("size"), base["size"], 0.01, 0.3)
    out["outline_w"] = _num(st.get("outline_w"), base["outline_w"], 0, 0.03)
    out["margin_v"] = _num(st.get("margin_v"), base["margin_v"], 0, 0.5)
    out["align"] = int(_num(st.get("align"), 2, 1, 9))
    for k in ("bold", "box", "uppercase", "karaoke"):
        out[k] = bool(st.get(k, False))
    for k in ("primary", "highlight", "outline"):
        out[k] = str(st.get(k, base[k]))
    out["font"] = str(st.get("font", "Arial"))
    return out


def to_ass(cues: list[dict], style: dict | str | None, width: int, height: int) -> str:
    st = dict(STYLES["classic"])
    if isinstance(style, str):
        st.update(STYLES.get(style, {}))
    elif style:
        st.update(STYLES.get(str(style.get("preset", "")), {}))
        st.update({k: v for k, v in style.items() if k != "preset"})
    st = _clean_style(st)
    width, height = max(2, int(width)), max(2, int(height))
    short = min(width, height)
    size = max(12, int(round(st["size"] * height if height <= width else st["size"] * height * 0.62)))
    outline = max(1, int(round(st["outline_w"] * short)))
    margin_v = int(st["margin_v"] * height)
    font = re.sub(r"[^\w \-]", "", str(st["font"]))[:60] or "Arial"
    primary = hex_to_ass(st["primary"])
    secondary = hex_to_ass("#FFFFFF")
    border_style = 3 if st["box"] else 1
    back = hex_to_ass("#000000", 0x80) if st["box"] else hex_to_ass("#000000", 0xFF)
    head = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},{primary},{secondary},{hex_to_ass(st['outline'])},{back},{-1 if st['bold'] else 0},0,0,0,100,100,0,0,{border_style},{outline},0,{st['align']},{int(width*0.06)},{int(width*0.06)},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    def t(x: float) -> str:
        cs = int(round(max(0, x) * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"

    lines = []
    for c in cues:
        up = (lambda x: x.upper()) if st["uppercase"] else (lambda x: x)
        text = up(ass_text(c.get("text", "")))
        if st["karaoke"] and c.get("words"):
            parts = []
            for w in c["words"]:
                cs = max(1, int(round(_num(w.get("end", 0), 0, 0, 1e6) * 100 - _num(w.get("start", 0), 0, 0, 1e6) * 100)))
                parts.append(f"{{\\k{cs}}}{up(ass_text(str(w.get('word', '')).strip()))}")  # tags are ours; the word is sanitised
            text = " ".join(parts)
        lines.append(f"Dialogue: 0,{t(_num(c.get('start'), 0, 0, 1e7))},{t(_num(c.get('end'), 0, 0, 1e7))},Default,,0,0,0,,{text}")
    return head + "\n".join(lines) + "\n"


def align_script(lines: list[str], words: list[dict]) -> list[dict]:
    """Assign start/end times to script lines using recognised word timings (sequence alignment on normalised tokens)."""
    import difflib

    def norm(t: str) -> str:
        return re.sub(r"[^a-z0-9']", "", t.lower())

    heard = [(norm(w["word"]), w) for w in words if norm(w["word"])]
    htok = [h[0] for h in heard]
    script_tokens, owner = [], []
    for li, line in enumerate(lines):
        for tok in line.split():
            n = norm(tok)
            if n:
                script_tokens.append(n)
                owner.append(li)
    sm = difflib.SequenceMatcher(None, script_tokens, htok, autojunk=False)
    times: dict[int, list[tuple[float, float]]] = {}
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            w = heard[b + k][1]
            times.setdefault(owner[a + k], []).append((w["start"], w["end"]))
    cues, last_end = [], 0.0
    for li, line in enumerate(lines):
        if li in times:
            s, e = min(t[0] for t in times[li]), max(t[1] for t in times[li])
        else:
            s, e = last_end, last_end + max(1.0, len(line.split()) / 2.7)
        s = max(s, last_end)
        e = max(e, s + 0.5)
        cues.append({"start": round(s, 3), "end": round(e, 3), "text": line, "matched": li in times})
        last_end = e
    return cues
