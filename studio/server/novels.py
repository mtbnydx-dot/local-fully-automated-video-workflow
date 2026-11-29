"""Local novel previews and reusable whole-book reading results."""
import shutil
import traceback
from bisect import bisect_right
from functools import lru_cache
from itertools import accumulate
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from scriptpipe.llm import DEFAULT_KEY_NAME, GLMClient, load_key
from scriptpipe.reading import CONTEXT_TOKENS, prepare_source, preview_source, stage_prompts
from .files import ROOT, STORE, TEXT_EXTENSIONS, project_file, read, relative, write_json
from .schema import settings

router = APIRouter(prefix="/api/fs")
BOOK_INPUT = {"brief": {"episode_count": None, "target_episode_duration_seconds": None,
                        "target_season_duration_seconds": None, "dialogue_language": "Chinese"}, "editor_notes": ""}


@lru_cache(maxsize=1)
def _preview(source, size, mtime_ns, context_tokens, max_tokens):
    return preview_source(source, context_tokens, max_tokens, BOOK_INPUT)


def source_preview(path, context_tokens, max_tokens):
    source = project_file(path, TEXT_EXTENSIONS)
    stat = source.stat()
    return _preview(source, stat.st_size, stat.st_mtime_ns, context_tokens, max_tokens or settings().script.max_tokens)


@router.get("/novel-preview")
def preview(path: str, context_tokens: int = Query(CONTEXT_TOKENS, gt=0), max_tokens: int | None = Query(None, gt=0)):
    _, info = source_preview(path, context_tokens, max_tokens)
    return info


@router.get("/novel-chapter")
def chapter_text(path: str, chapter: int = Query(ge=1), context_tokens: int = Query(CONTEXT_TOKENS, gt=0),
                 max_tokens: int | None = Query(None, gt=0)):
    paragraphs, info = source_preview(path, context_tokens, max_tokens)
    if chapter > info["chapterCount"]:
        raise ValueError(f"章节须在 1–{info['chapterCount']} 范围内")
    chapter = info["chapters"][chapter - 1]
    rows = paragraphs[chapter["startParagraph"] - 1:chapter["endParagraph"]]
    return {"text": "\n".join(row["text"] for row in rows)[:12000]}


def cache_directory(source):
    slug = relative(source).replace("%", "%25").replace("/", "%2F")
    return STORE / "_novels" / slug


def source_info(source):
    stat = source.stat()
    return {"path": relative(source), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def analysis_status(source):
    identity = source_info(source)
    saved = read(cache_directory(source) / "meta.json", {})
    if all(saved.get(k) == v for k, v in identity.items()):
        return saved
    return {**identity, "status": "idle", "error": None}


@router.get("/novel-analyze")
def get_analysis(path: str):
    return analysis_status(project_file(path, TEXT_EXTENSIONS))


class AnalysisRequest(BaseModel):
    path: str
    model: str | None = None
    reasoning_effort: Literal["low", "high", "max"] | None = None
    context_tokens: int = Field(CONTEXT_TOKENS, gt=0)


@router.post("/novel-analyze", status_code=202)
def start_analysis(data: AnalysisRequest):
    from .jobs import launch
    source = project_file(data.path, TEXT_EXTENSIONS)
    meta = analysis_status(source)
    if meta["status"] in ("complete", "running"):
        return meta
    directory = cache_directory(source)
    if meta["status"] == "idle" and (directory / "reading").is_dir():
        shutil.rmtree(directory / "reading")
    script = settings().script
    meta.update(status="running", error=None, model=data.model or script.model,
                reasoning_effort=data.reasoning_effort or script.reasoning_effort, context_tokens=data.context_tokens,
                max_tokens=script.max_tokens, concurrency=script.concurrency)
    write_json(directory / "meta.json", meta)
    launch(directory, "novel", relative(source))
    return meta


async def analyze(source):
    directory = cache_directory(source)
    meta = read(directory / "meta.json")
    try:
        key = "GLMKEY" if meta["model"].startswith("glm") else DEFAULT_KEY_NAME
        client = GLMClient(load_key(ROOT / ".env", key), directory / "api", model=meta["model"],
                           reasoning_effort=meta["reasoning_effort"], max_tokens=meta["max_tokens"],
                           concurrency=meta["concurrency"])
        try:
            paragraphs, season_map = await prepare_source(
                source, directory, client, stage_prompts(), BOOK_INPUT, chapters=None, whole_book_season=None,
                context_tokens=meta["context_tokens"], max_tokens=meta["max_tokens"], analyze_book=True)
        finally:
            await client.close()
        meta.update(status="complete", **reading_results(directory, paragraphs, season_map))
    except Exception as exc:
        traceback.print_exc()
        meta.update(status="failed", error=str(exc))
    write_json(directory / "meta.json", meta)


def reading_results(directory, paragraphs, season_map):
    starts = season_map["chapter_starts"]
    chars = list(accumulate((len(p["text"]) for p in paragraphs), initial=0))

    def bounds(first, last):
        return {"startChapter": bisect_right(starts, first - 1), "endChapter": bisect_right(starts, last - 1),
                "startParagraph": first, "endParagraph": last, "charCount": chars[last] - chars[first - 1]}

    first, seasons = 1, []
    for number, item in enumerate(season_map["seasons"], 1):
        last = item["end_paragraph"]
        seasons.append({**bounds(first, last), "seasonNumber": number, "logline": item["logline"]})
        first = last + 1
    chunks = []
    for first, last in season_map["book_chunks"]:
        path = directory / "reading" / f"source_paragraphs_{first}_{last}.json"
        chunks.append({**bounds(first, last), "summary": read(path)["material_map"]})
    return {"seasons": seasons, "chunks": chunks}


def reuse_reading(source, output):
    if analysis_status(source)["status"] == "complete":
        directory = cache_directory(source)
        shutil.copytree(directory / "reading", output / "reading", dirs_exist_ok=True)
        shutil.copy2(directory / "source.paragraphs.json", output)
