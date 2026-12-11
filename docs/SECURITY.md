# Security model

Creator Hub is a local web app. The risks are other websites talking to it, and the app touching files or running programs it shouldn't.

| Threat | Mitigation |
| --- | --- |
| A website you visit calls `localhost:8765` | Server binds to `127.0.0.1` only. A pure-ASGI guard checks the `Host` header (DNS-rebinding), the `Origin` header, and a **per-launch random token** (`X-CH-Token` header, or `?token=` for media elements and WebSockets). `/api/health` is the only public route. |
| Browser reads arbitrary files | The browser never sends file paths to read. Files enter by upload (magic-byte sniffed) and are served by asset id with Range support. All paths are confined to the app's folders (`confine()`). |
| Imported originals overwritten | Originals are stored read-only; every operation writes a new derived asset with a parent link. Deletion moves files to the trash and warns if the asset is used. |
| Shell injection from prompts or filenames | No shell is ever used. Subprocesses go through one `run()` helper with an **executable allowlist** (ffmpeg, ffprobe, llama-server, piper, realesrgan-ncnn-vulkan, nvidia-smi) and argv lists. EDL values are typed and validated; filter text is escaped. |
| SSRF via configurable engine URLs | LLM, Ollama and ComfyUI URLs must resolve to loopback (`assert_loopback`). |
| Secrets | The Hugging Face token is stored locally, never returned by the API (masked), and redacted from logs and diagnostic reports. Settings export omits secrets. |
| Malicious model files | Pickle-based formats are flagged; `.safetensors` and `.gguf` are preferred; downloads are SHA-256 verified when the Hub provides a hash. Models are never executed by the app other than loaded by the runtime you installed. |
| Workflows doing unwanted things | Validation blocks loops and mismatched types; saving files requires an approval step unless explicitly opted in per node. Nothing runs on a schedule; workflows start only when you press Run. |
| Voice misuse | No cloning engine is included; the consent record flow exists for a future one. |
| Impersonating publishing | The planner never contacts a platform. |

**Limits.** A local token protects against other websites, not against other programs running as you on the same computer. Use a standard OS account and keep the data folder private. The guard and path confinement are covered by automated tests (`backend/tests/test_security_and_core.py`), but this has not had an independent security review.
