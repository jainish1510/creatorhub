import subprocess
import time

import pytest

from conftest import upload, wait_job


def probe_dims(client, aid):
    a = client.get(f"/api/assets/{aid}").json()
    return a["width"], a["height"], a["duration"]


def run_op(client, **body):
    r = client.post("/api/media/op", json=body)
    assert r.status_code == 200, r.text
    j = wait_job(client, r.json()["job_id"], 120)
    assert j["status"] == "succeeded", j
    return j["result"]


# ------------------------------------------------------------------ EDL / render
def test_edl_compiles_expected_filters(client):
    from app.media import edl as E

    info = lambda i: {"path": f"/m/{i}.mp4", "has_audio": i != 2, "width": 1920, "height": 1080}
    edl = E.EDL(clips=[E.Clip(asset_id=1, start=1, end=5, speed=3, fade_in=0.5), E.Clip(asset_id=2, start=0, end=2)], aspect="9:16", resolution="1080p", rotate=0,
                music=E.Music(asset_id=3), normalize_audio=True)
    c = E.compile_edl(edl, info)
    assert (c.width, c.height) == (1080, 1920)
    fg = c.filter_complex
    assert "atempo=2.0,atempo=1.50000" in fg  # 3x speed is chained, atempo max is 2
    assert "anullsrc" in fg  # clip without audio gets silence so concat stays in sync
    assert "sidechaincompress" in fg and "loudnorm" in fg and "concat=n=2" in fg
    assert abs(c.total - (4 / 3 + 2)) < 1e-6
    assert c.args.count("-i") == 3
    with pytest.raises(ValueError):
        E.Clip(asset_id=1, start=5, end=5)


def test_render_through_api_with_preset(client, sample_video):
    a = upload(client, sample_video)
    r = client.post("/api/video/render", json={"edl": {"clips": [{"asset_id": a["id"], "start": 1, "end": 3}, {"asset_id": a["id"], "start": 4, "end": 6, "speed": 2, "fade_out": 0.3}]}, "preset": "shorts_vertical", "name": "my short"})
    assert r.status_code == 200, r.text
    j = wait_job(client, r.json()["job_id"], 120)
    assert j["status"] == "succeeded", j
    w, h, d = probe_dims(client, j["result"]["asset_id"])
    assert (w, h) == (1080, 1920) and abs(d - 3.0) < 0.3
    out = client.get(f"/api/assets/{j['result']['asset_id']}").json()
    assert out["origin"] == "export" and out["parent_asset_id"] == a["id"]
    assert client.get(f"/api/assets/{a['id']}").json()["sha256"] == a["sha256"]  # original untouched
    assert client.post("/api/video/render", json={"edl": {"clips": [{"asset_id": a["id"], "start": 3, "end": 1}]}}).status_code in (400, 422)


def test_burned_subtitles_render(client, sample_video):
    a = upload(client, sample_video)
    cues = [{"start": 0.2, "end": 2, "text": "Hello creators"}, {"start": 2.2, "end": 4, "text": "Second line"}]
    r = client.post("/api/video/render", json={"edl": {"clips": [{"asset_id": a["id"], "start": 0, "end": 5}], "subtitles": {"cues": cues, "style": "bold"}}, "name": "subbed"})
    assert wait_job(client, r.json()["job_id"], 120)["status"] == "succeeded"


# ------------------------------------------------------------------ silence / audio
@pytest.fixture()
def gappy_audio(tmp_path):
    p = tmp_path / "gappy.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.5", "-f", "lavfi", "-i", "sine=frequency=550:duration=1",
                    "-filter_complex", "[0:a]aformat=sample_rates=44100:channel_layouts=mono[a];[1:a]aformat=sample_rates=44100:channel_layouts=mono[b];[2:a]aformat=sample_rates=44100:channel_layouts=mono[c];[a][b][c]concat=n=3:v=0:a=1", str(p)], check=True)
    return p


def test_silence_detection_and_removal(client, gappy_audio):
    a = upload(client, gappy_audio)
    s = client.post("/api/video/silence", json={"asset_id": a["id"], "noise_db": -40, "min_duration": 0.5}).json()
    assert len(s["segments"]) == 1 and 1.3 < s["total_silence"] < 1.7
    res = run_op(client, op="audio_remove_silence", asset_id=a["id"], format="wav")
    _, _, dur = probe_dims(client, res["asset_id"])
    assert 1.8 < dur < 2.4 and res["removed_seconds"] > 1.2


def test_audio_tools(client, sample_audio):
    a = upload(client, sample_audio)
    mp3 = run_op(client, op="audio_convert", asset_id=a["id"], format="mp3")
    assert client.get(f"/api/assets/{mp3['asset_id']}").json()["name"].endswith(".mp3")
    trimmed = run_op(client, op="audio_trim", asset_id=a["id"], start=0.5, end=1.5)
    assert abs(probe_dims(client, trimmed["asset_id"])[2] - 1.0) < 0.1
    merged = run_op(client, op="audio_merge", asset_id=a["id"], asset_ids=[a["id"]], format="wav")
    assert abs(probe_dims(client, merged["asset_id"])[2] - 6.0) < 0.2
    run_op(client, op="audio_normalize", asset_id=a["id"], format="wav")
    run_op(client, op="audio_cleanup", asset_id=a["id"], format="wav")
    mix = run_op(client, op="audio_mix_music", asset_id=a["id"], other_asset_id=a["id"], format="wav", volume=0.3)
    assert mix["asset_id"]
    wf = client.get(f"/api/assets/{a['id']}/waveform").json()
    assert len(wf["peaks"]) > 50 and max(wf["peaks"]) == 1.0


def test_video_ops(client, sample_video):
    a = upload(client, sample_video)
    th = run_op(client, op="video_thumbnail", asset_id=a["id"], best_frame=True)
    assert probe_dims(client, th["asset_id"])[:2] == (640, 360)
    small = run_op(client, op="video_compress", asset_id=a["id"], target_mb=0.2, resolution="480p")
    assert client.get(f"/api/assets/{small['asset_id']}").json()["size"] < 0.2 * 1048576 * 1.3  # lands near the requested size
    run_op(client, op="video_extract_audio", asset_id=a["id"], format="mp3")
    conv = run_op(client, op="video_convert", asset_id=a["id"], format="webm")
    assert client.get(f"/api/assets/{conv['asset_id']}").json()["name"].endswith(".webm")
    # wrong media type is rejected up front
    img = client.post("/api/media/op", json={"op": "image_crop", "asset_id": a["id"]})
    assert img.status_code == 400


def test_image_ops(client, sample_image):
    a = upload(client, sample_image)
    crop = run_op(client, op="image_crop", asset_id=a["id"], x=10, y=10, w=100, h=80)
    assert probe_dims(client, crop["asset_id"])[:2] == (100, 80)
    assert client.post("/api/media/op", json={"op": "image_crop", "asset_id": a["id"], "x": 350, "y": 0, "w": 100, "h": 80}).status_code == 200
    rs = run_op(client, op="image_resize", asset_id=a["id"], width=200, mode="fit")
    assert probe_dims(client, rs["asset_id"])[:2] == (200, 150)
    up = run_op(client, op="image_upscale", asset_id=a["id"], factor=2)
    assert probe_dims(client, up["asset_id"])[:2] == (800, 600) and up["method"] in ("lanczos", "realesrgan-ncnn-vulkan")
    cut = run_op(client, op="image_remove_bg", asset_id=a["id"])
    assert cut["method"] == "opencv-grabcut"
    bg = run_op(client, op="image_replace_bg", asset_id=cut["asset_id"], color="#ff0000")
    meme = run_op(client, op="image_meme", asset_id=a["id"], top="when the render finishes", bottom="at 99%")
    conv = run_op(client, op="image_convert", asset_id=a["id"], format="jpg")
    assert client.get(f"/api/assets/{conv['asset_id']}").json()["mime"] == "image/jpeg"
    from PIL import Image
    import io

    mask = Image.new("L", (400, 300), 0)
    mask.paste(255, (150, 100, 250, 200))
    buf = io.BytesIO()
    mask.save(buf, "PNG")
    m = client.post("/api/assets/upload", files={"file": ("mask.png", buf.getvalue())}).json()
    inp = run_op(client, op="image_inpaint", asset_id=a["id"], other_asset_id=m["id"])
    assert inp["method"] == "opencv-telea"


def test_batch_resize_tool(client, sample_image):
    ids = [upload(client, sample_image)["id"] for _ in range(3)]
    r = client.post("/api/tools/batch_image_resize/run", json={"params": {"width": 100, "mode": "fit"}, "asset_ids": ids}).json()
    assert len(r["job_ids"]) == 3
    for j in r["job_ids"]:
        res = wait_job(client, j)
        assert res["status"] == "succeeded"
        assert probe_dims(client, res["result"]["asset_id"])[0] == 100


# ------------------------------------------------------------------ subtitles
def test_subtitle_parsing_formats_and_alignment():
    from app.media import subtitles as S

    srt = "1\n00:00:01,000 --> 00:00:03,500\nHello there\n\n2\n00:00:04,000 --> 00:00:06,000\nGeneral Kenobi\n"
    cues = S.parse(srt, "a.srt")
    assert cues[0] == {"start": 1.0, "end": 3.5, "text": "Hello there"}
    assert S.parse(S.to_vtt(cues), "a.vtt") == cues
    ass = S.to_ass(cues, "highlight", 1080, 1920)
    assert "PlayResX: 1080" in ass and "Dialogue: 0,0:00:01.00,0:00:03.50" in ass
    words = [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate("this is a long sentence. And another one here".split())]
    seg = S.segment_words(words, max_chars=20)
    assert len(seg) >= 2 and all(len(c["text"]) <= 26 for c in seg)
    kar = S.to_ass([{"start": 0, "end": 2, "text": "hi there", "words": [{"word": "hi", "start": 0, "end": 1}, {"word": "there", "start": 1, "end": 2}]}], "highlight", 1080, 1920)
    assert "\\k100" in kar
    al = S.align_script(["this is a line", "and another one"], [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate("this is a line and another one".split())])
    assert al[0]["start"] == 0 and al[1]["start"] == 2.0 and all(c["matched"] for c in al)
    shifted = S.shift(cues, 0, 3.0, 5.0)
    assert shifted[0]["start"] == 0 and shifted[0]["end"] == 0.5


# ------------------------------------------------------------------ clipper
def test_clip_pipeline_end_to_end(client, sample_video):
    vid = upload(client, sample_video)
    srt = ("1\n00:00:00,000 --> 00:00:02,500\nWhy do most edits feel slow?\n\n2\n00:00:02,600 --> 00:00:05,000\nBecause nobody cuts the dead air out of the start.\n\n"
           "3\n00:00:05,200 --> 00:00:07,800\nThat is the one tip I wish I knew earlier!\n")
    sub = client.post("/api/assets/text", json={"content": srt, "name": "talk.srt", "kind": "subtitle", "parent_id": vid["id"]}).json()
    r = client.post("/api/video/clips/analyze", json={"asset_id": vid["id"], "transcript_asset_id": sub["id"], "n": 1, "min_duration": 3, "max_duration": 7, "use_llm": False})
    assert r.status_code == 200, r.text
    j = wait_job(client, r.json()["job_id"], 120)
    assert j["status"] == "succeeded", j
    res = j["result"]
    assert res["clips"] and res["llm_used"] is False and "virality" in res["disclaimer"]
    clip = res["clips"][0]
    assert set(clip["factors"]) >= {"hook", "pace", "audio_energy", "self_contained"} and 3 <= clip["end"] - clip["start"] <= 7.01
    rr = client.post("/api/video/clips/render", json={"asset_id": vid["id"], "transcript_asset_id": sub["id"], "clips": [{"start": clip["start"], "end": clip["end"], "focus_x": clip.get("focus_x")}], "options": {"aspect": "9:16", "resolution": "720p", "captions": True}})
    jr = wait_job(client, rr.json()["job_id"], 120)
    assert jr["status"] == "succeeded", jr
    w, h, d = probe_dims(client, jr["result"]["asset_ids"][0])
    assert (w, h) == (720, 1280) and abs(d - (clip["end"] - clip["start"])) < 0.4


def test_clip_scoring_with_llm_ratings_blend(client, fake_llm, sample_video):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    vid = upload(client, sample_video)
    lines = "".join(f"{i+1}\n00:00:{i*2:02d},000 --> 00:00:{i*2+1:02d},800\nSentence number {i} is here and it ends well.\n\n" for i in range(4))
    sub = client.post("/api/assets/text", json={"content": lines, "name": "t.srt", "kind": "subtitle"}).json()
    j = wait_job(client, client.post("/api/video/clips/analyze", json={"asset_id": vid["id"], "transcript_asset_id": sub["id"], "n": 2, "min_duration": 2, "max_duration": 4}).json()["job_id"], 120)
    assert j["status"] == "succeeded" and j["result"]["llm_used"] is True
    assert any("llm_score" in c for c in j["result"]["clips"]) or j["result"]["n_candidates"] > 0


def test_transcribe_without_engine_gives_install_help(client, sample_audio):
    a = upload(client, sample_audio)
    j = wait_job(client, client.post("/api/transcribe", json={"asset_id": a["id"]}).json()["job_id"])
    assert j["status"] == "failed" and ("faster-whisper" in j["error"] or "speech-recognition" in j["error"])


def test_tts_and_image_without_models_say_so(client):
    j = wait_job(client, client.post("/api/tts", json={"text": "hello"}).json()["job_id"])
    assert j["status"] == "failed" and "Piper" in j["error"] or "voice" in j["error"]
    j = wait_job(client, client.post("/api/image/generate", json={"prompt": "a cat"}).json()["job_id"])
    assert j["status"] == "failed" and "image model" in j["error"]


# ------------------------------------------------------------------ comfyui adapter against a stand-in server
def test_comfyui_adapter_protocol(tmp_path):
    from fastapi import FastAPI, Request
    from fastapi.responses import Response

    from app.ai import image as comfy
    from conftest import Server

    app = FastAPI()
    queued = []

    @app.get("/system_stats")
    def stats():
        return {}

    @app.post("/prompt")
    async def prompt(req: Request):
        body = await req.json()
        queued.append(body["prompt"])
        return {"prompt_id": "pid12345"}

    @app.get("/history/{pid}")
    def hist(pid: str):
        return {pid: {"status": {"status_str": "success"}, "outputs": {"7": {"images": [{"filename": "o.png", "subfolder": "", "type": "output"}]}}}}

    @app.get("/view")
    def view():
        from PIL import Image
        import io

        b = io.BytesIO()
        Image.new("RGB", (64, 64), "red").save(b, "PNG")
        return Response(b.getvalue(), media_type="image/png")

    with Server(app) as srv:
        from app.core.config import Settings, set_settings

        s = Settings(data_root=tmp_path)
        set_settings(s)
        from app.db.session import init_engine, migrate

        init_engine(s.db_path)
        migrate(s.db_path)
        from app.services import prefs
        from app.db.session import session_scope

        with session_scope() as db:
            prefs.set_many(db, {"comfyui_url": srv.url})
        out = tmp_path / "o"
        out.mkdir()
        files = comfy.generate({"checkpoint": "sd15.safetensors", "prompt": "a red square", "negative": "blurry", "width": 64, "height": 64, "steps": 4, "cfg": 7, "seed": 5, "count": 2}, out)
        assert len(files) == 2 and files[0].read_bytes()[:4] == b"\x89PNG"
        wf = queued[0]
        assert wf["1"]["inputs"]["ckpt_name"] == "sd15.safetensors" and wf["2"]["inputs"]["text"] == "a red square" and wf["3"]["inputs"]["text"] == "blurry"
        assert wf["5"]["inputs"]["seed"] == 5 and queued[1]["5"]["inputs"]["seed"] == 6 and wf["4"]["class_type"] == "EmptyLatentImage"


# ------------------------------------------------------------------ local tools
def test_local_tools(client, sample_image):
    t = lambda tid, **p: client.post(f"/api/tools/{tid}/run", json={"params": p}).json()["result"]
    assert t("aspect_ratio", width=1920, height=1080, target_width=1280) == {"ratio": "16:9", "decimal": 1.7778, "name": "Widescreen (YouTube, TV)", "scaled": {"width": 1280, "height": 720}}
    r = t("readability", text="This is short. It is easy to say out loud. Great for videos.")
    assert r["words"] == 13 and r["flesch_reading_ease"] > 70 and r["speaking_time_seconds"] > 0
    rep = t("repetition", text="great editing tips great editing tips and more great editing tips for editing")
    assert rep["repeated_phrases"][0]["phrase"] == "great editing tips" and rep["repeated_words"][0]["word"] in ("editing", "great")
    fmt = t("subtitle_format", text="1\n00:00:00,000 --> 00:00:00,300\nThis is a rather long subtitle line that needs wrapping nicely\n", format="vtt", max_chars=20, max_lines=3, min_dur=1, offset=1)
    assert fmt["output"].startswith("WEBVTT") and "00:00:01.000" in fmt["output"]
    ts = t("text_to_subtitle", text="One sentence here. Another sentence follows.", duration=10, wpm=160, format="srt", max_chars=42)
    assert ts["cues"] == 2 and "00:00:10,000" in ts["output"]
    h = t("color_harmony", hex="#0071e3")
    assert len(h["triadic"]) == 3 and h["contrast_on_white"] > 3
    a = upload(client, sample_image)
    pal = t("image_palette", asset_id=a["id"], k=3)
    assert len(pal["colors"]) == 3 and pal["colors"][0]["hex"].startswith("#")
    assert t("image_metadata", asset_id=a["id"])["width"] == 400
    assert client.post("/api/tools/readability/run", json={"params": {"text": ""}}).status_code == 400
    tools = client.get("/api/tools").json()
    assert len(tools) >= 27 and all(x["fields"] for x in tools)


def test_originality_checks_only_local_library(client):
    client.post("/api/drafts", json={"title": "Old script", "body": "the quick brown fox jumps over the lazy dog every single morning without fail"})
    r = client.post("/api/tools/originality/run", json={"params": {"text": "he said the quick brown fox jumps over the lazy dog every single morning and left"}}).json()["result"]
    assert r["matches"] and r["matches"][0]["overlap_pct"] > 30 and "internet" in r["disclaimer"]


def test_growth_analyzers(client):
    r = client.post("/api/growth/titles", json={"titles": ["5 Editing Mistakes You Should Stop Making", "video"], "keyword": "editing"}).json()
    assert r["results"][0]["rule_score"] > r["results"][1]["rule_score"] and "not a performance prediction" in r["label"]
    k = client.post("/api/growth/keywords", json={"text": "video editing tips\nvideo editing software\nbest camera for vlogs\ncamera settings vlog"}).json()
    assert k["groups"][0]["head_term"] in ("video", "editing", "camera", "vlogs")
    csv = "title,views,ctr\nA,1000,5.1%\nB,2000,6.2%\n"
    client.post("/api/growth/analytics/import", json={"csv": csv, "platform": "youtube"})
    an = client.get("/api/growth/analytics").json()[0]
    assert an["numeric"]["views"]["sum"] == 3000 and an["source"] == "imported platform data"


def test_planner_and_ics(client):
    c = client.post("/api/planner/campaigns", json={"name": "Launch"}).json()
    e = client.post("/api/planner/entries", json={"title": "Post tips", "platform": "X", "planned_at": "2030-01-05T10:00:00", "campaign_id": c["id"]}).json()
    assert len(e["checklist"]) == 6
    client.patch(f"/api/planner/entries/{e['id']}", json={"status": "posted", "posted_url": "https://x.com/me/1"})
    assert client.get("/api/planner/history").json()[0]["posted_url"].startswith("https://x.com")
    assert client.get("/api/planner/campaigns").json()[0]["posted"] == 1
    ics = client.get("/api/planner/export.ics").text
    assert "BEGIN:VEVENT" in ics and "20300105T100000" in ics
    assert len(client.get("/api/planner/entries?start=2030-01-01T00:00:00&end=2030-02-01T00:00:00").json()) == 1


# ------------------------------------------------------------------ workflows
def test_workflow_validation_rules(client):
    from app.workflows.engine import TEMPLATES, validate_graph

    bad_type = {"nodes": [{"id": "a", "type": "ai.tts", "params": {}}, {"id": "b", "type": "ai.highlights", "params": {}}], "edges": [{"id": "e", "source": "a", "target": "b", "sourceHandle": "asset", "targetHandle": "transcript"}]}
    assert any("Cannot connect" in e for e in validate_graph(bad_type))
    loop = {"nodes": [{"id": "a", "type": "ai.llm", "params": {}}, {"id": "b", "type": "ai.llm", "params": {}}],
            "edges": [{"id": "1", "source": "a", "target": "b", "sourceHandle": "text", "targetHandle": "input"}, {"id": "2", "source": "b", "target": "a", "sourceHandle": "text", "targetHandle": "input"}]}
    assert any("loop" in e for e in validate_graph(loop))
    save_no_approval = {"nodes": [{"id": "a", "type": "input.text", "params": {}}, {"id": "b", "type": "output.save", "params": {}}], "edges": [{"id": "1", "source": "a", "target": "b", "sourceHandle": "text", "targetHandle": "value"}]}
    assert any("approval" in e.lower() for e in validate_graph(save_no_approval))
    assert all(validate_graph(t["graph"]) == [] for t in TEMPLATES)
    assert client.post("/api/workflows/validate", json=loop).json()["errors"]


def test_workflow_runs_pauses_for_approval_and_resumes(client, fake_llm):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    graph = {"nodes": [{"id": "n1", "type": "input.text", "params": {"text": "tips"}, "position": {"x": 0, "y": 0}},
                       {"id": "n2", "type": "ai.llm", "params": {"prompt": "Topic: {input}"}, "position": {"x": 0, "y": 0}},
                       {"id": "n3", "type": "logic.approval", "params": {"message": "ok?"}, "position": {"x": 0, "y": 0}},
                       {"id": "n4", "type": "output.save", "params": {}, "position": {"x": 0, "y": 0}}],
             "edges": [{"id": "e1", "source": "n1", "target": "n2", "sourceHandle": "text", "targetHandle": "input"}, {"id": "e2", "source": "n2", "target": "n3", "sourceHandle": "text", "targetHandle": "value"},
                       {"id": "e3", "source": "n3", "target": "n4", "sourceHandle": "value", "targetHandle": "value"}]}
    wf = client.post("/api/workflows", json={"name": "T", "graph": graph}).json()
    assert wf["errors"] == []
    ex = client.post(f"/api/workflows/{wf['id']}/run", json={}).json()
    j = wait_job(client, ex["job_id"], 60)
    assert j["status"] == "succeeded"
    e = client.get(f"/api/workflows/executions/{ex['id']}").json()
    assert e["status"] == "waiting_approval" and e["steps"]["n2"]["status"] == "succeeded" and e["steps"]["n3"]["status"] == "waiting"
    assert "n4" not in e["steps"]  # nothing saved before the human approves
    n_calls = len(fake_llm.calls)
    appr = client.post(f"/api/workflows/executions/{ex['id']}/approve").json()
    wait_job(client, appr["job_id"], 60)
    e = client.get(f"/api/workflows/executions/{ex['id']}").json()
    assert e["status"] == "succeeded" and e["steps"]["n4"]["status"] == "succeeded"
    assert len(fake_llm.calls) == n_calls  # finished steps are not re-run on resume


def test_workflow_failure_and_retry_from_failed_step(client):
    graph = {"nodes": [{"id": "n1", "type": "input.text", "params": {"text": "x"}, "position": {"x": 0, "y": 0}}, {"id": "n2", "type": "ai.llm", "params": {}, "position": {"x": 0, "y": 0}}],
             "edges": [{"id": "e1", "source": "n1", "target": "n2", "sourceHandle": "text", "targetHandle": "input"}]}
    wf = client.post("/api/workflows", json={"name": "F", "graph": graph}).json()
    ex = client.post(f"/api/workflows/{wf['id']}/run", json={}).json()
    wait_job(client, ex["job_id"], 60)
    e = client.get(f"/api/workflows/executions/{ex['id']}").json()
    assert e["status"] == "failed" and e["steps"]["n1"]["status"] == "succeeded" and "text-generation model" in e["steps"]["n2"]["error"]
    assert client.post(f"/api/workflows/executions/{ex['id']}/retry").status_code == 200
    builtin = [w for w in client.get("/api/workflows").json() if w["builtin"]]
    assert len(builtin) == 4 and client.put(f"/api/workflows/{builtin[0]['id']}", json={"name": "x", "graph": builtin[0]["graph"]}).status_code == 409


def test_estimator_and_license():
    from app.models_center.license import classify
    from app.services import estimator

    hw4 = {"gpus": [{"vram_total_mb": 4096, "vram_free_mb": 3800}], "ram_total_mb": 8192, "ram_available_mb": 5000}
    small = estimator.llm(int(0.8 * 2**30), "Llama-3.2-1B-Instruct-Q4_K_M.gguf", hw4)
    big = estimator.llm(int(4.7 * 2**30), "Qwen2.5-7B-Instruct-Q4_K_M.gguf", hw4)
    assert small["gpu_fully_fits"] and small["speed"] == "fast" and small["n_gpu_layers"] == 999
    assert not big["gpu_fully_fits"] and big["n_gpu_layers"] > 0 and big["speed"] == "usable" and any("Partial" in n for n in big["notes"])
    cpu = estimator.llm(int(4.7 * 2**30), "x-7B-Q4_K_M.gguf", {"gpus": [], "ram_total_mb": 8192, "ram_available_mb": 6000})
    assert cpu["speed"] == "slow" and cpu["n_gpu_layers"] == 0 and any("CPU" in n for n in cpu["notes"])
    assert estimator.image("sdxl-base", 7 * 2**30, hw4)["low_vram"] is True
    assert estimator.image("flux1-dev", 23 * 2**30, hw4)["requires_larger_gpu"] is True
    assert estimator.estimate("video_generation", "x", 10**10, hw4)["speed"] == "not_recommended"
    assert classify("apache-2.0")["class"] == "permissive" and classify("llama3.1")["class"] == "restricted" and classify(None)["class"] == "unknown"
    assert "gated" in classify("mit", gated=True)["message"]
