"""Visual-workflow executor. Steps persist their outputs, so a run can pause at an approval,
survive a restart, or resume from the failed step without redoing finished work."""
from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Callable

from ..core.errors import AppError, Cancelled
from ..db.models import Asset, Workflow, WorkflowExecution, now
from ..db.session import session_scope
from ..services import pipelines as PL
from ..services import storage

log = logging.getLogger("creatorhub.workflows")

# type system: an output type may connect to an input of the same type, or "any"
NODE_TYPES: dict[str, dict] = {
    "input.text": {"label": "Text input", "cat": "Input", "inputs": {}, "outputs": {"text": "text"}, "params": [{"name": "text", "type": "textarea", "label": "Text"}]},
    "input.asset": {"label": "Library asset", "cat": "Input", "inputs": {}, "outputs": {"asset": "asset"}, "params": [{"name": "asset_id", "type": "asset", "label": "Asset"}]},
    "ai.transcribe": {"label": "Transcribe", "cat": "AI", "inputs": {"asset": "asset"}, "outputs": {"transcript": "transcript", "text": "text", "subtitles": "asset"}, "params": [{"name": "language", "type": "text", "label": "Language code (optional)"}]},
    "ai.llm": {"label": "LLM task", "cat": "AI", "inputs": {"input": "text"}, "outputs": {"text": "text"}, "params": [{"name": "prompt", "type": "textarea", "label": "Instruction (use {input} for the incoming text)"}]},
    "ai.titles": {"label": "Generate titles", "cat": "AI", "inputs": {"input": "text"}, "outputs": {"text": "text"}, "params": [{"name": "n", "type": "number", "label": "How many", "default": 8}]},
    "ai.highlights": {"label": "Find highlights", "cat": "AI", "inputs": {"asset": "asset", "transcript": "transcript"}, "outputs": {"clips": "clips"}, "params": [{"name": "n", "type": "number", "label": "Clips", "default": 3}, {"name": "min_duration", "type": "number", "label": "Min seconds", "default": 20}, {"name": "max_duration", "type": "number", "label": "Max seconds", "default": 60}]},
    "video.render_clips": {"label": "Render clips", "cat": "Video", "inputs": {"asset": "asset", "clips": "clips", "transcript": "transcript"}, "outputs": {"assets": "assets"}, "params": [{"name": "aspect", "type": "select", "options": ["9:16", "1:1", "16:9"], "default": "9:16", "label": "Aspect"}, {"name": "captions", "type": "boolean", "default": True, "label": "Burn captions"}]},
    "ai.image": {"label": "Generate image", "cat": "AI", "inputs": {"prompt": "text"}, "outputs": {"asset": "asset"}, "params": [{"name": "width", "type": "number", "default": 768}, {"name": "height", "type": "number", "default": 432}]},
    "ai.tts": {"label": "Voiceover", "cat": "Audio", "inputs": {"text": "text"}, "outputs": {"asset": "asset"}, "params": [{"name": "speed", "type": "number", "default": 1}]},
    "video.assemble": {"label": "Assemble video", "cat": "Video", "inputs": {"images": "assets", "audio": "asset"}, "outputs": {"asset": "asset"}, "params": []},
    "video.subtitle": {"label": "Burn subtitles", "cat": "Video", "inputs": {"video": "asset", "subtitles": "asset"}, "outputs": {"asset": "asset"}, "params": [{"name": "style", "type": "select", "options": ["classic", "minimal", "bold", "highlight"], "default": "classic"}]},
    "logic.condition": {"label": "Condition", "cat": "Logic", "inputs": {"value": "any"}, "outputs": {"true": "any", "false": "any"}, "params": [{"name": "op", "type": "select", "options": ["is_not_empty", "contains", "longer_than"], "default": "is_not_empty"}, {"name": "arg", "type": "text"}]},
    "logic.approval": {"label": "Manual approval", "cat": "Logic", "inputs": {"value": "any"}, "outputs": {"value": "any"}, "params": [{"name": "message", "type": "text", "default": "Review before continuing"}]},
    "output.save": {"label": "Save to library", "cat": "Output", "inputs": {"value": "any"}, "outputs": {}, "params": [{"name": "tag", "type": "text", "label": "Tag"}, {"name": "confirm_auto_save", "type": "boolean", "default": False, "label": "Allow saving without an approval step"}]},
}


def compatible(src: str, dst: str) -> bool:
    return src == dst or "any" in (src, dst) or (src == "asset" and dst == "assets")


def validate_graph(g: dict) -> list[str]:
    errs = []
    nodes = {n["id"]: n for n in g.get("nodes", [])}
    for n in nodes.values():
        if n["type"] not in NODE_TYPES:
            errs.append(f"Unknown node type {n['type']}")
    adj: dict[str, list[str]] = defaultdict(list)
    indeg = {i: 0 for i in nodes}
    for e in g.get("edges", []):
        s, t = nodes.get(e["source"]), nodes.get(e["target"])
        if not s or not t or s["type"] not in NODE_TYPES or t["type"] not in NODE_TYPES:
            errs.append("Edge refers to a missing node")
            continue
        so = NODE_TYPES[s["type"]]["outputs"].get(e.get("sourceHandle") or next(iter(NODE_TYPES[s["type"]]["outputs"]), ""))
        ti = NODE_TYPES[t["type"]]["inputs"].get(e.get("targetHandle") or next(iter(NODE_TYPES[t["type"]]["inputs"]), ""))
        if so is None or ti is None:
            errs.append(f"Bad connection {s['type']} → {t['type']}")
        elif not compatible(so, ti):
            errs.append(f"Cannot connect {so} output to {ti} input ({NODE_TYPES[s['type']]['label']} → {NODE_TYPES[t['type']]['label']})")
        adj[e["source"]].append(e["target"])
        indeg[e["target"]] = indeg.get(e["target"], 0) + 1
    q = deque(i for i, d in indeg.items() if d == 0)
    seen = 0
    while q:
        x = q.popleft()
        seen += 1
        for y in adj[x]:
            indeg[y] -= 1
            if indeg[y] == 0:
                q.append(y)
    if seen != len(nodes):
        errs.append("The workflow contains a loop; connections must flow one way")
    # saving without an approval upstream needs an explicit opt-in
    for n in nodes.values():
        if n["type"] == "output.save" and not (n.get("params") or {}).get("confirm_auto_save"):
            if not _has_upstream(nodes, g.get("edges", []), n["id"], "logic.approval"):
                errs.append("'Save to library' needs a Manual approval step before it (or tick 'Allow saving without an approval step').")
    return errs


def _has_upstream(nodes: dict, edges: list, nid: str, typ: str) -> bool:
    seen, stack = set(), [nid]
    while stack:
        x = stack.pop()
        for e in edges:
            if e["target"] == x and e["source"] not in seen:
                seen.add(e["source"])
                if nodes[e["source"]]["type"] == typ:
                    return True
                stack.append(e["source"])
    return False


def topo(g: dict) -> list[str]:
    nodes = [n["id"] for n in g["nodes"]]
    indeg = {i: 0 for i in nodes}
    adj = defaultdict(list)
    for e in g["edges"]:
        adj[e["source"]].append(e["target"])
        indeg[e["target"]] += 1
    q = deque(i for i in nodes if indeg[i] == 0)
    out = []
    while q:
        x = q.popleft()
        out.append(x)
        for y in adj[x]:
            indeg[y] -= 1
            if indeg[y] == 0:
                q.append(y)
    return out


class Env:
    def __init__(self, progress: Callable, cancel: Callable[[], bool], project_id: int | None, log_fn: Callable[[str], None]):
        self.progress, self.cancel, self.project_id, self.log = progress, cancel, project_id, log_fn


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def run_node(n: dict, inputs: dict, env: Env) -> dict:
    t, p = n["type"], n.get("params") or {}
    if t == "input.text":
        return {"text": p.get("text", "")}
    if t == "input.asset":
        if not p.get("asset_id"):
            raise AppError("Choose an asset for this input node", 400)
        return {"asset": int(p["asset_id"])}
    if t == "ai.transcribe":
        r = PL.transcribe_asset(int(_first(inputs["asset"])), p.get("language") or None, env.progress, env.cancel, env.project_id)
        return {"transcript": r["transcript_asset_id"], "text": r["text"], "subtitles": r["subtitle_asset_id"]}
    if t == "ai.llm":
        text = str(inputs.get("input", ""))
        prompt = (p.get("prompt") or "{input}").replace("{input}", text)
        from ..ai import llm as L
        from ..ai import prompts as P
        from ..services import resources

        llm = L.resolve_llm()
        try:
            out = llm.chat([{"role": "system", "content": P.SYSTEM}, {"role": "user", "content": prompt}], max_tokens=1500)
        finally:
            resources.manager.done("llm")
        return {"text": out.strip()}
    if t == "ai.titles":
        r = PL.run_assist("title", str(inputs.get("input", "")), {"n": int(p.get("n", 8))}, env.progress, lambda e: None, env.cancel)
        return {"text": "\n".join(r["variants"])}
    if t == "ai.highlights":
        with session_scope() as db:
            segs = PL.load_transcript(db, int(inputs["transcript"]))
        res = PL.analyze_clips(int(_first(inputs["asset"])), segs, {"n": int(p.get("n", 3)), "min_duration": p.get("min_duration", 20), "max_duration": p.get("max_duration", 60), "aspect": "9:16"}, env.progress, env.cancel)
        return {"clips": res["clips"]}
    if t == "video.render_clips":
        asset = int(_first(inputs["asset"]))
        clips = inputs.get("clips") or []
        segs = None
        if p.get("captions", True) and inputs.get("transcript"):
            with session_scope() as db:
                segs = PL.load_transcript(db, int(inputs["transcript"]))
        ids = []
        for i, c in enumerate(clips):
            env.cancel() and (_ for _ in ()).throw(Cancelled())
            ids.append(PL.render_clip(asset, c["start"], c["end"], {"aspect": p.get("aspect", "9:16"), "captions": p.get("captions", True), "focus_x": c.get("focus_x")}, segs,
                                      lambda pr, s="": env.progress((i + pr) / max(1, len(clips)), f"Clip {i + 1}/{len(clips)}"), env.cancel, env.project_id, f"clip_{i + 1}"))
        return {"assets": ids}
    if t == "ai.image":
        r = PL.generate_images({"prompt": str(inputs.get("prompt", "")), "width": int(p.get("width", 768)), "height": int(p.get("height", 432)), "count": 1}, env.progress, env.cancel, env.project_id)
        return {"asset": r["asset_ids"][0]}
    if t == "ai.tts":
        return {"asset": PL.synth_voiceover(str(inputs.get("text", "")), None, float(p.get("speed", 1)), env.project_id, env.progress, env.cancel)}
    if t == "video.assemble":
        imgs = inputs.get("images") or []
        imgs = imgs if isinstance(imgs, list) else [imgs]
        return {"asset": PL.assemble_slideshow([int(i) for i in imgs], int(_first(inputs["audio"])) if inputs.get("audio") else None, env.project_id, env.progress, env.cancel)}
    if t == "video.subtitle":
        from ..media import subtitles as S

        with session_scope() as db:
            sa = storage.get_asset(db, int(_first(inputs["subtitles"])))
            cues = S.parse(storage.abs_path(sa).read_text("utf-8-sig"), sa.name)
            vid = int(_first(inputs["video"]))
            va = db.get(Asset, vid)
            dur = va.duration or 1
        out = PL.render_edl({"clips": [{"asset_id": vid, "start": 0, "end": dur}], "subtitles": {"cues": cues, "style": p.get("style", "classic")}}, env.project_id, "subtitled", env.progress, env.cancel)
        return {"asset": out}
    if t == "logic.condition":
        v = inputs.get("value")
        op, arg = p.get("op", "is_not_empty"), p.get("arg", "")
        ok = bool(v) if op == "is_not_empty" else (str(arg).lower() in str(v).lower() if op == "contains" else len(str(v)) > int(arg or 0))
        return {"__branch": "true" if ok else "false", "true": v, "false": v}
    if t == "logic.approval":
        return {"value": inputs.get("value")}
    if t == "output.save":
        v = inputs.get("value")
        ids = [int(x) for x in (v if isinstance(v, list) else [v]) if isinstance(x, int)]
        with session_scope() as db:
            for aid in ids:
                a = db.get(Asset, aid)
                if a and p.get("tag"):
                    a.tags = sorted(set((a.tags or []) + [p["tag"]]))
                if a and env.project_id and not a.project_id:
                    a.project_id = env.project_id
        return {"saved": ids, "text": v if isinstance(v, str) else ""}
    raise AppError(f"Node type {t} cannot be executed", 500)


def run_execution(exec_id: int, progress: Callable, cancel: Callable[[], bool]) -> dict:
    with session_scope() as db:
        ex = db.get(WorkflowExecution, exec_id)
        graph, steps, inputs0 = ex.graph, dict(ex.steps or {}), ex.inputs or {}
        ex.status, ex.pause_requested = "running", False
        project_id = (inputs0 or {}).get("project_id")
    nodes = {n["id"]: n for n in graph["nodes"]}
    order = topo(graph)
    skipped: set[str] = set()

    def save(**kw):
        with session_scope() as db:
            ex = db.get(WorkflowExecution, exec_id)
            ex.steps = dict(steps)
            for k, v in kw.items():
                setattr(ex, k, v)

    for idx, nid in enumerate(order):
        n = nodes[nid]
        st = steps.get(nid, {})
        if st.get("status") in ("succeeded",):
            continue
        # gather inputs
        ins: dict = {}
        blocked = False
        for e in graph["edges"]:
            if e["target"] != nid:
                continue
            up = steps.get(e["source"], {})
            if up.get("status") == "skipped" or e["source"] in skipped:
                blocked = True
                continue
            outs = up.get("outputs", {})
            if "__branch" in outs and e.get("sourceHandle") and e["sourceHandle"] != outs["__branch"]:
                blocked = True
                continue
            sh = e.get("sourceHandle") or next(iter(NODE_TYPES[nodes[e["source"]]["type"]]["outputs"]), None)
            th = e.get("targetHandle") or next(iter(NODE_TYPES[n["type"]]["inputs"]), "input")
            val = outs.get(sh)
            if th in ins and isinstance(ins[th], list) and isinstance(val, list):
                ins[th] = ins[th] + val
            elif th in ins:
                ins[th] = [ins[th]] if not isinstance(ins[th], list) else ins[th]
                ins[th].append(val)
            else:
                ins[th] = val
        if blocked and not ins:
            steps[nid] = {"status": "skipped"}
            skipped.add(nid)
            save()
            continue
        if n["type"] == "logic.approval" and st.get("status") != "approved":
            steps[nid] = {"status": "waiting", "message": (n.get("params") or {}).get("message", "Review before continuing"), "preview": ins.get("value")}
            save(status="waiting_approval", current=nid)
            return {"status": "waiting_approval", "node": nid}
        with session_scope() as db:
            pr = db.get(WorkflowExecution, exec_id).pause_requested
        if pr:
            save(status="paused", current=nid)
            return {"status": "paused"}
        if cancel():
            save(status="cancelled")
            raise Cancelled()
        steps[nid] = {"status": "running", "started": now().isoformat()}
        save(current=nid)
        logs: list[str] = []
        env = Env(lambda p, s="": progress((idx + p) / len(order), f"{NODE_TYPES[n['type']]['label']}: {s}"), cancel, project_id, logs.append)
        try:
            outs = run_node(n, ins, env)
            steps[nid] = {"status": "succeeded", "outputs": outs, "finished": now().isoformat()}
            if n["type"] == "logic.approval":
                steps[nid]["status"] = "succeeded"
        except Cancelled:
            steps[nid] = {"status": "cancelled"}
            save(status="cancelled")
            raise
        except AppError as e:
            steps[nid] = {"status": "failed", "error": e.message}
            save(status="failed", finished_at=now())
            return {"status": "failed", "node": nid, "error": e.message}
        except Exception as e:  # noqa: BLE001
            log.exception("workflow node failed")
            steps[nid] = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
            save(status="failed", finished_at=now())
            return {"status": "failed", "node": nid, "error": str(e)}
        save()
    save(status="succeeded", finished_at=now(), current="")
    return {"status": "succeeded"}


TEMPLATES = [
    {"name": "Long video → short clips", "description": "Transcribe, find highlights, render vertical clips with captions, then approve before saving.",
     "graph": {"nodes": [
         {"id": "n1", "type": "input.asset", "position": {"x": 0, "y": 80}, "params": {}},
         {"id": "n2", "type": "ai.transcribe", "position": {"x": 260, "y": 80}, "params": {}},
         {"id": "n3", "type": "ai.highlights", "position": {"x": 520, "y": 80}, "params": {"n": 3}},
         {"id": "n4", "type": "video.render_clips", "position": {"x": 780, "y": 80}, "params": {"aspect": "9:16", "captions": True}},
         {"id": "n5", "type": "logic.approval", "position": {"x": 1040, "y": 80}, "params": {"message": "Check the rendered clips before saving"}},
         {"id": "n6", "type": "output.save", "position": {"x": 1300, "y": 80}, "params": {"tag": "clips"}}],
         "edges": [{"id": "e1", "source": "n1", "target": "n2", "sourceHandle": "asset", "targetHandle": "asset"}, {"id": "e2", "source": "n1", "target": "n3", "sourceHandle": "asset", "targetHandle": "asset"},
                   {"id": "e3", "source": "n2", "target": "n3", "sourceHandle": "transcript", "targetHandle": "transcript"}, {"id": "e4", "source": "n1", "target": "n4", "sourceHandle": "asset", "targetHandle": "asset"},
                   {"id": "e5", "source": "n3", "target": "n4", "sourceHandle": "clips", "targetHandle": "clips"}, {"id": "e6", "source": "n2", "target": "n4", "sourceHandle": "transcript", "targetHandle": "transcript"},
                   {"id": "e7", "source": "n4", "target": "n5", "sourceHandle": "assets", "targetHandle": "value"}, {"id": "e8", "source": "n5", "target": "n6", "sourceHandle": "value", "targetHandle": "value"}]}},
    {"name": "Topic → faceless video", "description": "Write a script, voice it, create an image, assemble a video, then approve before saving.",
     "graph": {"nodes": [
         {"id": "n1", "type": "input.text", "position": {"x": 0, "y": 100}, "params": {"text": "Why sleep matters for creators"}},
         {"id": "n2", "type": "ai.llm", "position": {"x": 260, "y": 100}, "params": {"prompt": "Write a 150-word narration script about: {input}. Plain spoken sentences only."}},
         {"id": "n3", "type": "ai.tts", "position": {"x": 520, "y": 40}, "params": {}},
         {"id": "n4", "type": "ai.image", "position": {"x": 520, "y": 200}, "params": {"width": 768, "height": 432}},
         {"id": "n5", "type": "video.assemble", "position": {"x": 780, "y": 100}, "params": {}},
         {"id": "n6", "type": "logic.approval", "position": {"x": 1040, "y": 100}, "params": {"message": "Review the video before saving"}},
         {"id": "n7", "type": "output.save", "position": {"x": 1300, "y": 100}, "params": {"tag": "faceless"}}],
         "edges": [{"id": "e1", "source": "n1", "target": "n2", "sourceHandle": "text", "targetHandle": "input"}, {"id": "e2", "source": "n2", "target": "n3", "sourceHandle": "text", "targetHandle": "text"},
                   {"id": "e3", "source": "n1", "target": "n4", "sourceHandle": "text", "targetHandle": "prompt"}, {"id": "e4", "source": "n4", "target": "n5", "sourceHandle": "asset", "targetHandle": "images"},
                   {"id": "e5", "source": "n3", "target": "n5", "sourceHandle": "asset", "targetHandle": "audio"}, {"id": "e6", "source": "n5", "target": "n6", "sourceHandle": "asset", "targetHandle": "value"},
                   {"id": "e7", "source": "n6", "target": "n7", "sourceHandle": "value", "targetHandle": "value"}]}},
    {"name": "Script → title & description pack", "description": "Turn a script or notes into title options and a description, then approve before saving.",
     "graph": {"nodes": [
         {"id": "n1", "type": "input.text", "position": {"x": 0, "y": 80}, "params": {"text": ""}},
         {"id": "n2", "type": "ai.titles", "position": {"x": 260, "y": 20}, "params": {"n": 8}},
         {"id": "n3", "type": "ai.llm", "position": {"x": 260, "y": 180}, "params": {"prompt": "Write a YouTube description (2-sentence summary, bullet list of topics, call to action) for:\n{input}"}},
         {"id": "n4", "type": "logic.approval", "position": {"x": 520, "y": 20}, "params": {"message": "Review the titles"}},
         {"id": "n5", "type": "logic.approval", "position": {"x": 520, "y": 180}, "params": {"message": "Review the description"}},
         {"id": "n6", "type": "output.save", "position": {"x": 780, "y": 20}, "params": {"tag": "titles"}},
         {"id": "n7", "type": "output.save", "position": {"x": 780, "y": 180}, "params": {"tag": "description"}}],
         "edges": [{"id": "e1", "source": "n1", "target": "n2", "sourceHandle": "text", "targetHandle": "input"}, {"id": "e2", "source": "n1", "target": "n3", "sourceHandle": "text", "targetHandle": "input"},
                   {"id": "e3", "source": "n2", "target": "n4", "sourceHandle": "text", "targetHandle": "value"}, {"id": "e4", "source": "n3", "target": "n5", "sourceHandle": "text", "targetHandle": "value"},
                   {"id": "e5", "source": "n4", "target": "n6", "sourceHandle": "value", "targetHandle": "value"}, {"id": "e6", "source": "n5", "target": "n7", "sourceHandle": "value", "targetHandle": "value"}]}},
    {"name": "Article → social post pack", "description": "Turn an article or transcript into a LinkedIn post, an X thread and a newsletter intro, then approve before saving.",
     "graph": {"nodes": [
         {"id": "n1", "type": "input.text", "position": {"x": 0, "y": 120}, "params": {"text": ""}},
         {"id": "n2", "type": "ai.llm", "position": {"x": 260, "y": 20}, "params": {"prompt": "Write a LinkedIn post (strong first line, short paragraphs, one question at the end) based on:\n{input}"}},
         {"id": "n3", "type": "ai.llm", "position": {"x": 260, "y": 160}, "params": {"prompt": "Write an X thread of 5 numbered posts, each under 280 characters, based on:\n{input}"}},
         {"id": "n4", "type": "ai.llm", "position": {"x": 260, "y": 300}, "params": {"prompt": "Write a warm 80-word newsletter intro for:\n{input}"}},
         {"id": "n5", "type": "logic.approval", "position": {"x": 520, "y": 20}, "params": {"message": "Review the LinkedIn post"}},
         {"id": "n6", "type": "logic.approval", "position": {"x": 520, "y": 160}, "params": {"message": "Review the thread"}},
         {"id": "n7", "type": "logic.approval", "position": {"x": 520, "y": 300}, "params": {"message": "Review the newsletter intro"}},
         {"id": "n8", "type": "output.save", "position": {"x": 780, "y": 20}, "params": {"tag": "linkedin"}},
         {"id": "n9", "type": "output.save", "position": {"x": 780, "y": 160}, "params": {"tag": "x-thread"}},
         {"id": "n10", "type": "output.save", "position": {"x": 780, "y": 300}, "params": {"tag": "newsletter"}}],
         "edges": [{"id": "a1", "source": "n1", "target": "n2", "sourceHandle": "text", "targetHandle": "input"}, {"id": "a2", "source": "n1", "target": "n3", "sourceHandle": "text", "targetHandle": "input"}, {"id": "a3", "source": "n1", "target": "n4", "sourceHandle": "text", "targetHandle": "input"},
                   {"id": "a4", "source": "n2", "target": "n5", "sourceHandle": "text", "targetHandle": "value"}, {"id": "a5", "source": "n3", "target": "n6", "sourceHandle": "text", "targetHandle": "value"}, {"id": "a6", "source": "n4", "target": "n7", "sourceHandle": "text", "targetHandle": "value"},
                   {"id": "a7", "source": "n5", "target": "n8", "sourceHandle": "value", "targetHandle": "value"}, {"id": "a8", "source": "n6", "target": "n9", "sourceHandle": "value", "targetHandle": "value"}, {"id": "a9", "source": "n7", "target": "n10", "sourceHandle": "value", "targetHandle": "value"}]}},
]


def seed_templates(db) -> None:
    for t in TEMPLATES:
        if not db.query(Workflow).filter(Workflow.name == t["name"], Workflow.builtin == True).first():  # noqa: E712
            db.add(Workflow(name=t["name"], description=t["description"], graph=t["graph"], builtin=True))
