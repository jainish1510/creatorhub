# Model installation guide

Creator Hub does not bundle or auto-download any model. Everything is chosen in **Model Center**, and every download shows its size, license and hardware fit before you confirm.

## What you need for each feature

| Feature | Needs | Notes |
| --- | --- | --- |
| Writing (Create, Repurpose, hooks, ideas…) | A **GGUF instruction model** and the **llama.cpp `llama-server`** binary — or a running **Ollama** | The clip finder also works without it (heuristics only) |
| Transcripts, clip finder, subtitle sync | A **faster-whisper** model + `pip install faster-whisper` (setup.bat offers this) | Or import an existing `.srt`/`.vtt` and skip Whisper |
| Voiceovers | A **Piper voice** + `pip install piper-tts` (or `piper` on PATH) | Synthetic voices only; voice cloning is not available |
| Image generation | **ComfyUI** installed locally + an image checkpoint | Set ComfyUI's folder in Settings → Engines |
| Video/audio/image editing, thumbnails, planner, tools | Nothing beyond FFmpeg | Works with no AI models |

## Suggested starting points

Pick by memory, not by name. The *Recommended* tab ranks the catalog for your machine; sizes there are approximate until you open the repository.

| Your PC | Writing model (Q4_K_M GGUF) | Whisper | Images |
| --- | --- | --- | --- |
| CPU only, 8 GB RAM | 1–1.5B (about 0.8–1.1 GB) | `tiny` / `base` | skip |
| 4 GB VRAM | 3B (about 2 GB), partly on GPU | `base` / `small` | SD 1.5-class, 512 px |
| 6 GB VRAM | 3B fully on GPU, or 7B with partial offload (slower) | `small` | SD 1.5 / SDXL-turbo-class at lower sizes, low-memory mode |

Turn on **Settings → Engines → Low-memory mode** on 8 GB RAM.

## Installing the engines

**llama-server (writing).** Download the Windows build from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases) (the CUDA build if you have an NVIDIA GPU; otherwise the CPU build). Put `llama-server.exe` on your `PATH` or in `%USERPROFILE%\CreatorHub\bin`. Creator Hub starts and stops it for you and only ever talks to it on `127.0.0.1`.

**Ollama (alternative).** Install from ollama.com, pull a model there, then in Model Center → *Add existing* use it for writing.

**faster-whisper.** `scripts\setup.bat` can install it. Models are fetched from Model Center, not by the library at runtime.

**Piper.** `pip install piper-tts` (offered by setup.bat) then download a voice (`.onnx` + `.onnx.json`) from Model Center.

**ComfyUI.** Install it from its own project, run it once, then set its folder in Settings → Engines. Creator Hub starts it on demand.

## Downloading a model

1. **Recommended** tab: *Review & install*, or **Search Hugging Face** and open a repository.
2. Choose the file (for GGUF, exactly one quantization; Q4_K_M is a good default).
3. Read the **review screen**: download size vs free disk, license class, pickle-format warnings, estimated GPU/RAM need.
4. Tick the confirmation and download. Downloads are resumable, checksum-verified and can be paused.
5. In **Installed**, press **Test**, then **Make default** if needed.

Gated models require you to accept the terms on Hugging Face and add your own token in Settings → General. The token is stored locally and never displayed or logged.

## Licenses

The app classifies the declared license as permissive / copyleft / restricted / unknown. That is a convenience, not legal advice. Read the model card, especially for commercial use, attribution requirements and acceptable-use clauses.

## Already have models?

Use **Model Center → Add existing**, type the path to a file or folder. It is registered in place (not copied) and never modified.
