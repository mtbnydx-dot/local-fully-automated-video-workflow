from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, JsonValue, model_validator

from imagepipe.cli import _load_config
from scriptpipe.llm import DEFAULT_CONCURRENCY, DEFAULT_MAX_TOKENS, DEFAULT_MODEL
from .files import ROOT, STORE, manifest, read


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


StepNumber = Annotated[int, Field(ge=1, le=11)]
STEP_DEFS = read(ROOT / "studio/steps.json")


class StepOverride(BaseModel):
    model: str | None = None
    reasoning_effort: Literal["low", "high", "max"] | None = None
    max_tokens: int | None = Field(None, gt=0)
    temperature: float | None = Field(None, ge=0, le=2)
    concurrency: int | None = Field(None, gt=0)
    provider: Literal["codex", "gpt"] | None = None
    effort: Literal["low", "medium", "high"] | None = None
    jobs_per_worker: int | None = Field(None, ge=1, le=5)
    max_active_jobs: int | None = Field(None, ge=1)
    quality: Literal["auto", "low", "medium", "high", "xhigh", "max"] | None = None
    complexity: Literal["low", "medium", "high"] | None = None
    native_width: int | None = Field(None, gt=0)
    native_height: int | None = Field(None, gt=0)
    images_per_minute: int | None = Field(None, gt=0)
    prompts: dict[str, str] = {}


def step_prompts(task, step):
    config = manifest(task.store / "batch.json").get("stepConfigs", {}).get(str(step), {})
    return manifest(task.store / "prompts.json") | config.get("prompts", {})


def step_settings(batch, step, base=None, default_provider="codex"):
    edits = batch.get("stepConfigs", {}).get(str(step), {})
    provider = edits.get("provider", batch.get("imageProvider", default_provider))
    group = "script" if step <= 7 else provider
    base = base or (Settings.model_validate(batch["settings"]) if batch else settings())
    original = getattr(base, group)
    patch = {k: v for k, v in edits.items() if k in type(original).model_fields}
    return provider, base.model_copy(update={group: original.model_copy(update=patch)})


class StepPlan(BaseModel):
    stepConfigs: dict[StepNumber, StepOverride] = {}
    pauseSteps: list[StepNumber] = []
    skippedSteps: list[Literal[6, 8, 9, 10, 11]] = []

    @model_validator(mode="after")
    def resolve_steps(self):
        for step, config in self.stepConfigs.items():
            if config.prompts.keys() - set(STEP_DEFS[step-1]["templates"]):
                raise ValueError(f"模板不属于 Step {step}")
        skipped = set(self.skippedSteps)
        first_image = min((s for s in skipped if s >= 8), default=12)
        skipped.update(range(first_image, 12))
        if self.skippedSteps != sorted(skipped):
            self.skippedSteps = sorted(skipped)
        pauses = sorted(set(self.pauseSteps) - skipped)
        if self.pauseSteps != pauses:
            self.pauseSteps = pauses
        return self


class Batch(StepPlan):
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
    episodeCount: int | None = Field(default=None, ge=1)
    episodeMinutes: float = Field(gt=0)
    imageProvider: Literal["codex", "gpt"]
    scriptEpisodes: str = ""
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


class TaskEdits(StepPlan):
    notes: str = ""
    settings: Settings
    prompts: dict[str, str] = {}


class Resume(BaseModel):
    stopAt: StepNumber | None = None
    mode: Literal["next", "pause", "all"] = "pause"


class RunSteps(BaseModel):
    steps: list[StepNumber] = Field(min_length=1)
    episodes: str = ""
    overwrite: bool = False
    exportDelivery: bool = False
    deliveryName: str = ""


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
