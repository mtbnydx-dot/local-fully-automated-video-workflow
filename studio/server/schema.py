from typing import Any, Literal

from pydantic import BaseModel, Field, JsonValue

from imagepipe.cli import _load_config
from scriptpipe.llm import DEFAULT_CONCURRENCY, DEFAULT_MAX_TOKENS, DEFAULT_MODEL
from .files import ROOT, STORE, read


class ScriptOptions(BaseModel):
    model: str = DEFAULT_MODEL
    reasoning_effort: Literal["low", "high", "max"] = "high"
    concurrency: int = Field(default=DEFAULT_CONCURRENCY, ge=1)
    max_tokens: int = Field(default=DEFAULT_MAX_TOKENS, ge=1)
    stop_after: Literal["", "reading", "season", "openings", "plans", "drafts", "review"] = ""
    long_review: Literal["off", "report"] = "off"


class CodexOptions(BaseModel):
    model: str = "gpt-6.1-sol"
    effort: Literal["low", "medium", "high"] = "high"
    jobs_per_worker: int = Field(default=5, ge=1, le=5)
    max_active_jobs: int = Field(default=16, ge=1)
    auto_scene_anchors: bool = True


class GptOptions(BaseModel):
    model: str
    quality: Literal["low", "medium", "high", "xhigh", "max", "auto"]
    complexity: Literal["low", "medium", "high"]
    native_width: int = Field(gt=0)
    native_height: int = Field(gt=0)
    images_per_minute: int = Field(gt=0)
    max_reference_images: int = Field(ge=1, le=16)


class Settings(BaseModel):
    script: ScriptOptions
    codex: CodexOptions
    gpt: GptOptions


def settings():
    saved = read(STORE / "settings.json")
    if saved:
        return Settings.model_validate(saved)
    gpt = _load_config(ROOT / "configs/imagepipe.yaml", "gpt")
    codex = _load_config(ROOT / "configs/imagepipe_codex.yaml", "codex")
    return Settings(script=ScriptOptions(), codex=CodexOptions(max_active_jobs=codex.scheduler.max_active_jobs,
        auto_scene_anchors=codex.continuity.get("auto_scene_anchors", True)), gpt=GptOptions(
        **gpt.generation.model_dump(), images_per_minute=gpt.scheduler.images_per_minute,
        max_reference_images=gpt.api.max_reference_images))


class Batch(BaseModel):
    title: str = Field(min_length=1)
    sourceFile: str = Field(min_length=1)
    sourceText: str | None = None
    notes: str = ""
    prompts: dict[str, str] = {}
    stopAt: int | None = Field(default=None, ge=1, le=11)
    scope: Literal["window", "chapters", "book"]
    chapterFirst: int = Field(ge=1)
    chapterLast: int = Field(ge=1)
    seasonNumber: int = Field(ge=1)
    episodeCount: int = Field(ge=1)
    episodeMinutes: float = Field(gt=0)
    imageProvider: Literal["codex", "gpt"]
    episodes: str = ""
    settings: Settings


class Attachment(BaseModel):
    path: str
    label: str
    assetIds: list[str] = []


class Edit(BaseModel):
    recordId: str
    kind: Literal["deepseek_llm", "codex_cli", "gpt_image"]
    model: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    params: dict[str, Any]
    systemSkill: str = ""
    userPayload: dict = {}
    attachments: list[Attachment] = []


class TaskEdits(BaseModel):
    notes: str = ""
    settings: Settings
    prompts: dict[str, str] = {}


class Resume(BaseModel):
    stopAt: int = Field(ge=1, le=11)


class ScriptTrial(BaseModel):
    model: str = Field(min_length=1)
    reasoning_effort: Literal["low", "high", "max"] = "high"
    max_tokens: int = Field(gt=0)
    temperature: float = Field(default=0.7, ge=0, le=2)
    system: str = ""
    user: JsonValue


class ImageTrial(BaseModel):
    provider: Literal["codex", "gpt"]
    model: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    references: list[str] = []
    effort: Literal["low", "medium", "high"] = "high"
    quality: str = "auto"
    complexity: str = "high"
    size: str = Field(default="1152x2048", pattern=r"^\d+x\d+$")
