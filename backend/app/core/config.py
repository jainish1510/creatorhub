from __future__ import annotations

import json
import os
import secrets
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings:
    """Process-wide configuration. Storage locations can be re-pointed from the Settings page
    (kept in <data_root>/bootstrap.json because the DB itself lives under the data root)."""

    def __init__(self, data_root: str | Path | None = None, dev: bool | None = None, token: str | None = None, port: int | None = None):
        env = os.environ
        self.host = "127.0.0.1"
        self.port = int(port or env.get("CH_PORT", 8765))
        self.dev = bool(dev) if dev is not None else env.get("CH_DEV") == "1"
        self.data_root = Path(data_root or env.get("CH_DATA_ROOT") or Path.home() / "CreatorHub").expanduser().resolve()
        self.token = token or env.get("CH_TOKEN") or ("dev-token" if self.dev else secrets.token_urlsafe(32))
        self.hf_endpoint = env.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
        self.frontend_dist = Path(env.get("CH_FRONTEND_DIST") or REPO_DIR / "frontend" / "dist")
        self.catalog_path = REPO_DIR / "catalog" / "models.json"
        self._lock = threading.Lock()
        self.data_root.mkdir(parents=True, exist_ok=True)

    # ---- bootstrap overrides
    @property
    def _bootstrap_file(self) -> Path:
        return self.data_root / "bootstrap.json"

    def _bootstrap(self) -> dict:
        try:
            return json.loads(self._bootstrap_file.read_text("utf-8"))
        except Exception:
            return {}

    def set_bootstrap(self, **kv) -> None:
        with self._lock:
            data = self._bootstrap()
            data.update({k: v for k, v in kv.items()})
            self._bootstrap_file.write_text(json.dumps(data, indent=2), "utf-8")

    def _dir(self, key: str, default: str) -> Path:
        p = Path(self._bootstrap().get(key) or (self.data_root / default)).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        (self.data_root / "db").mkdir(parents=True, exist_ok=True)
        return self.data_root / "db" / "creatorhub.sqlite"

    @property
    def projects_dir(self) -> Path:
        return self._dir("projects_dir", "projects")

    @property
    def models_dir(self) -> Path:
        return self._dir("models_dir", "models")

    @property
    def library_dir(self) -> Path:
        return self._dir("library_dir", "library")

    @property
    def backups_dir(self) -> Path:
        return self._dir("backups_dir", "backups")

    @property
    def logs_dir(self) -> Path:
        return self._dir("logs_dir", "logs")

    @property
    def tmp_dir(self) -> Path:
        return self._dir("tmp_dir", "tmp")

    @property
    def bin_dir(self) -> Path:
        return self._dir("bin_dir", "bin")

    @property
    def trash_dir(self) -> Path:
        return self._dir("trash_dir", "trash")

    @property
    def allowed_hosts(self) -> set[str]:
        hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        if self.dev:
            hosts |= {"127.0.0.1:5173", "localhost:5173"}
        return hosts

    @property
    def allowed_origins(self) -> set[str]:
        return {f"http://{h}" for h in self.allowed_hosts}


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def set_settings(s: Settings) -> None:
    global _settings
    _settings = s
