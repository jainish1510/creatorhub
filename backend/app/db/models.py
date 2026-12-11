from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


def jcol(default=None):
    return mapped_column(JSON, default=default if default is not None else dict)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40), default="general")
    status: Mapped[str] = mapped_column(String(30), default="active")
    folder: Mapped[str] = mapped_column(String(500))
    notes: Mapped[str] = mapped_column(Text, default="")
    brand_kit_id: Mapped[int | None] = mapped_column(ForeignKey("brand_kits.id"), nullable=True)
    source_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict] = jcol()
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ProjectVersion(Base):
    __tablename__ = "project_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(200), default="")
    snapshot: Mapped[dict] = jcol()
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # video image audio subtitle font text template brand other
    name: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(800))  # relative to data root unless absolute (registered external)
    sha256: Mapped[str] = mapped_column(String(64), default="", index=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    mime: Mapped[str] = mapped_column(String(100), default="")
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict] = jcol()
    tags: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str] = mapped_column(String(30), default="imported")  # imported generated export derived
    is_original: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Collection(Base):
    __tablename__ = "collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    asset_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Generation(Base):
    __tablename__ = "generations"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300), default="")
    params: Mapped[dict] = jcol()
    prompt: Mapped[str] = mapped_column(Text, default="")
    model_name: Mapped[str] = mapped_column(String(300), default="")
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outputs: Mapped[list] = mapped_column(JSON, default=list)  # text variants or asset ids
    status: Mapped[str] = mapped_column(String(20), default="done")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    peak_vram_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ModelRecord(Base):
    __tablename__ = "models"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    repo_id: Mapped[str] = mapped_column(String(300), default="", index=True)
    revision: Mapped[str] = mapped_column(String(100), default="main")
    task: Mapped[str] = mapped_column(String(40), index=True)  # see MODEL_TASKS
    architecture: Mapped[str] = mapped_column(String(60), default="")
    format: Mapped[str] = mapped_column(String(30), default="")  # gguf safetensors ct2 onnx ollama
    quantization: Mapped[str] = mapped_column(String(30), default="")
    license: Mapped[str] = mapped_column(String(100), default="")
    license_class: Mapped[str] = mapped_column(String(20), default="unknown")
    local_path: Mapped[str] = mapped_column(String(800), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    runtimes: Mapped[list] = mapped_column(JSON, default=list)
    hw: Mapped[dict] = jcol()
    status: Mapped[str] = mapped_column(String(20), default="ready")  # ready missing
    verified: Mapped[str] = mapped_column(String(20), default="unverified")  # unverified sha_ok tested failed
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    test_result: Mapped[dict] = jcol()
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ModelDownload(Base):
    __tablename__ = "model_downloads"
    id: Mapped[int] = mapped_column(primary_key=True)
    repo_id: Mapped[str] = mapped_column(String(300))
    revision: Mapped[str] = mapped_column(String(100), default="main")
    task: Mapped[str] = mapped_column(String(40))
    files: Mapped[list] = mapped_column(JSON, default=list)  # [{path,size,sha256}]
    dest: Mapped[str] = mapped_column(String(800))
    bytes_done: Mapped[int] = mapped_column(Integer, default=0)
    bytes_total: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str] = mapped_column(String(20), default="queued")  # queued running paused failed done cancelled
    error: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = jcol()
    model_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    lane: Mapped[str] = mapped_column(String(10), default="cpu")  # gpu cpu io
    payload: Mapped[dict] = jcol()
    result: Mapped[dict] = jcol()
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    stage: Mapped[str] = mapped_column(String(200), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ContentDraft(Base):
    __tablename__ = "content_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # asset/draft this derives from
    source_kind: Mapped[str] = mapped_column(String(20), default="")  # asset | draft | text
    platform: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(60), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    variant_group: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # idea draft ready scheduled posted
    tags: Mapped[list] = mapped_column(JSON, default=list)
    params: Mapped[dict] = jcol()
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default="#0071e3")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CalendarEntry(Base):
    __tablename__ = "content_calendar"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("content_drafts.id", ondelete="SET NULL"), nullable=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    platform: Mapped[str] = mapped_column(String(40), default="")
    planned_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="planned")  # idea planned ready posted skipped
    checklist: Mapped[list] = mapped_column(JSON, default=list)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    posted_url: Mapped[str] = mapped_column(String(500), default="")
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Idea(Base):
    __tablename__ = "ideas"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(String(40), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Goal(Base):
    __tablename__ = "goals"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(String(300))
    target: Mapped[float] = mapped_column(Float, default=0)
    current: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(40), default="posts")
    due: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class BrandKit(Base):
    __tablename__ = "brand_kits"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    channel_name: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    logo_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    profile_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    intro_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outro_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    colors: Mapped[list] = mapped_column(JSON, default=list)
    fonts: Mapped[list] = mapped_column(JSON, default=list)
    tone: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    audience: Mapped[str] = mapped_column(Text, default="")
    thumbnail_style: Mapped[dict] = jcol()
    export_prefs: Mapped[dict] = jcol()
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Template(Base):
    __tablename__ = "templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))  # thumbnail workflow prompt
    name: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict] = jcol()
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)


class Workflow(Base):
    __tablename__ = "workflows"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    graph: Mapped[dict] = jcol()
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"), index=True)
    graph: Mapped[dict] = jcol()  # snapshot at start
    inputs: Mapped[dict] = jcol()
    status: Mapped[str] = mapped_column(String(24), default="queued")  # queued running waiting_approval paused failed succeeded cancelled
    steps: Mapped[dict] = jcol()  # node_id -> {status, outputs, error, log, started, finished}
    current: Mapped[str] = mapped_column(String(60), default="")
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pause_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AnalyticsImport(Base):
    __tablename__ = "analytics_imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(40), default="")
    filename: Mapped[str] = mapped_column(String(300), default="")
    columns: Mapped[list] = mapped_column(JSON, default=list)
    rows: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ExportRecord(Base):
    __tablename__ = "exports"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preset: Mapped[str] = mapped_column(String(60), default="")
    kind: Mapped[str] = mapped_column(String(30), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class EditHistory(Base):
    __tablename__ = "edit_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    op: Mapped[str] = mapped_column(String(60))
    params: Mapped[dict] = jcol()
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Preference(Base):
    __tablename__ = "preferences"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class AppLog(Base):
    __tablename__ = "app_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)
    level: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(100), default="")
    message: Mapped[str] = mapped_column(Text, default="")


class VoiceConsent(Base):
    __tablename__ = "voice_consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    speaker_name: Mapped[str] = mapped_column(String(200))
    statement: Mapped[str] = mapped_column(Text)
    reference_asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AnalysisNote(Base):
    """Growth Lab saved items: personas, series plans, competitor notes, comparisons."""
    __tablename__ = "growth_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    data: Mapped[dict] = jcol()
    ai_estimate: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
