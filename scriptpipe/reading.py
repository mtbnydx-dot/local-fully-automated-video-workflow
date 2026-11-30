"""Prepare a bounded, paragraph-addressable source for long-form season planning."""

import asyncio
import json
import re
from bisect import bisect_right
from pathlib import Path

from videopipe.prompts import PROMPT_DIR, template_text
from .llm import write_json


CONTEXT_TOKENS = 1_000_000
READER_CHARACTERS = 200_000
READER_BYTES = 3 * READER_CHARACTERS
CHAPTER = re.compile(r"^\s*(?:#{1,6}\s*)?(?:第[零〇一二三四五六七八九十百千万两\d]+[章回节]|chapter\s+\w+)", re.I)


def _size(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def _batches(weights, chapter_starts, limit):
    start = 0
    while start < len(weights):
        end = _window_end((weights[i] for i in range(start, len(weights))), chapter_starts, limit, start)
        yield start, end
        start = end


def _window_end(weights, chapter_starts, limit, start=0):
    """Prefer the last complete chapter that fits, then fall back to paragraphs."""
    end, used = start, 0
    for weight in weights:
        if used + weight > limit:
            if end == start:
                raise ValueError("A single reading item exceeds the source budget")
            boundary = bisect_right(chapter_starts, end) - 1
            if boundary >= 0 and chapter_starts[boundary] > start:
                end = chapter_starts[boundary]
            break
        end += 1
        used += weight
    return end


def stage_prompts(overrides=None):
    skill = template_text(PROMPT_DIR.parent / "skills/short-drama-writing/SKILL.md", overrides)

    def prompt(name):
        template = template_text(PROMPT_DIR / "script" / f"scriptpipe_{name}.txt", overrides)
        return f"{skill}\n\n# 当前阶段任务\n\n{template}"

    return prompt


def _budget(prompt, planning_input, context_tokens, max_tokens):
    # UTF-8 bytes conservatively bound source tokens without a model-specific tokenizer.
    templates = ("long_season_plan_zh", "long_reader_zh", "long_season_map_zh")
    budget = context_tokens - max_tokens - _size(planning_input) - 512 - max(
        len(prompt(name).encode("utf-8")) for name in templates)
    if budget < 256:
        raise ValueError("Increase --context-tokens or reduce --max-tokens to leave room for the source")
    return budget


def _source_index(path, budget, out=None):
    text = re.sub(r"\.mw-parser-output[^{}]*\{[^{}]*\}", "", path.read_text(encoding="utf-8-sig"))
    paragraph_limit = (min(READER_BYTES, budget) - 64) // 6
    paragraphs, starts, titles = [], [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        if CHAPTER.match(line):
            starts.append(len(paragraphs))
            titles.append(line.strip())
        for offset in range(0, len(line), paragraph_limit):
            paragraphs.append({"id": len(paragraphs) + 1, "text": line[offset:offset + paragraph_limit]})
    if not paragraphs:
        raise ValueError("Source contains no story paragraphs")
    if starts:
        starts[0] = 0  # Include any front matter with the first chapter.
    if out:
        (out / "source.cleaned.txt").write_text(text, encoding="utf-8")
        write_json(out / "source.paragraphs.json", paragraphs)
    return paragraphs, starts or [0], titles


def preview_source(path, context_tokens, max_tokens, planning_input):
    budget = _budget(stage_prompts(), planning_input, context_tokens, max_tokens)
    paragraphs, starts, titles = _source_index(path, budget)
    chapters = []
    for index, (start, end) in enumerate(zip(starts, starts[1:] + [len(paragraphs)]), 1):
        chapters.append({"index": index, "title": titles[index - 1] if titles else "全文（无章节标题）",
                         "charCount": sum(len(p["text"]) for p in paragraphs[start:end]),
                         "startParagraph": start + 1, "endParagraph": end})
    end = _window_end((_size(p) + 2 for p in paragraphs), starts, budget)
    return paragraphs, {"totalChars": sum(c["charCount"] for c in chapters), "totalParagraphs": len(paragraphs),
                        "chapterCount": len(chapters), "chapters": chapters,
                        "defaultWindowEndChapter": bisect_right(starts, end - 1),
                        "defaultWindowChars": sum(len(p["text"]) for p in paragraphs[:end])}


async def prepare_source(path: Path, out: Path, client, prompt, planning_input: dict, *,
                         chapters, whole_book_season, context_tokens, max_tokens, analyze_book=False, rerun_stage=None):
    """Return original numbered paragraphs and the selected season's P1 input."""
    directory = out / "reading"
    reader = prompt("long_reader_zh")
    seasons = prompt("long_season_map_zh")
    budget = _budget(prompt, planning_input, context_tokens, max_tokens)
    season_path = directory / "seasons.json"
    season_map = json.loads(season_path.read_text(encoding="utf-8")) if rerun_stage != "reading" and season_path.is_file() else {}
    if (season_map or rerun_stage) and (out / "source.paragraphs.json").is_file():
        paragraphs = json.loads((out / "source.paragraphs.json").read_text(encoding="utf-8"))
        headings = [i for i, p in enumerate(paragraphs) if CHAPTER.match(p["text"])]
        starts = [0, *headings[1:]]
    else:
        paragraphs, starts, _ = _source_index(path, budget, out)
    weights = [_size(p) + 2 for p in paragraphs]
    first, last = 0, len(paragraphs)
    if chapters:
        low, high = chapters
        if not 1 <= low <= high <= len(starts):
            raise ValueError(f"Chapter range must be within 1–{len(starts)}")
        first, last = starts[low - 1], (starts + [last])[high]
    elif whole_book_season is None and not analyze_book:
        first, last = next(_batches(weights, starts, budget))

    book_chunks = []

    async def read(name, payload):
        if analyze_book and "source_paragraphs" in payload:
            items = payload["source_paragraphs"]
            book_chunks.append([items[0]["id"], items[-1]["id"]])
        dest = directory / f"{name}.json"
        if dest.exists():
            return json.loads(dest.read_text(encoding="utf-8"))
        result = await client.complete(name, reader, payload)
        summary = result.get("material_map")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError(f"{name}: expected a nonempty material_map")
        write_json(dest, result)
        return result

    context = {}
    cached = _cached_book_chunks(directory, len(paragraphs)) if rerun_stage == "reading" else []
    if whole_book_season is not None or analyze_book:
        if not season_map:
            material = await _material(paragraphs, starts, weights, budget, read, summarize_all=analyze_book or bool(cached),
                                       book_chunks=cached, directory=directory)
            season_map = await client.complete("seasons", seasons, {**planning_input, **material})
            _season_bounds(season_map, len(paragraphs))
            if analyze_book:
                season_map["book_chunks"] = sorted(book_chunks)
            elif cached:
                season_map["book_chunks"] = cached
            write_json(season_path, season_map)
        if analyze_book:
            return paragraphs, {**season_map, "chapter_starts": starts}
        first, last, context = season_window(season_map, whole_book_season, season_path)
        budget -= _size(context)
    scope = {"source_range": [first + 1, last], **context}
    write_json(directory / "scope.json", scope)
    relative_starts = [index - first for index in starts if first <= index < last]
    material = await _material(paragraphs[first:last], relative_starts, weights[first:last], budget, read,
                               book_chunks=season_map.get("book_chunks", cached), directory=directory)
    return paragraphs, {"source_scope": scope, **material}


def _cached_book_chunks(directory, last):
    # Reading the entire book and reading one season can leave overlapping ranges in this directory.
    ranges = [tuple(map(int, path.stem.split("_")[-2:])) for path in directory.glob("source_paragraphs_*_*.json")]
    ends = {}
    for a, b in sorted(ranges, reverse=True):
        if b == last or b + 1 in ends:
            ends.setdefault(a, b)
    chunks = []
    first = 1
    while first in ends:
        chunks.append([first, ends[first]])
        first = ends[first] + 1
    return chunks


async def _material(paragraphs, starts, weights, budget, read, *, summarize_all=False, book_chunks=(), directory=None):
    if not summarize_all and sum(weights) <= budget:
        return {"source_paragraphs": paragraphs}

    async def merge(group):
        if len(group) == 1:
            return group[0]
        return await summarize(group, "source_maps", group[0]["source_range"][0], group[-1]["source_range"][1])

    async def summarize(items, field, first, last):
        result = await read(f"{field}_{first}_{last}", {field: items})
        return {"source_range": [first, last], "material_map": result["material_map"]}

    if book_chunks:
        # Keep the original evidence ranges for edge chunks. source_scope bounds the selected adaptation.
        first, last = paragraphs[0]["id"], paragraphs[-1]["id"]
        maps = []
        for a, b in book_chunks:
            if a <= last and b >= first:
                saved = json.loads((directory / f"source_paragraphs_{a}_{b}.json").read_text(encoding="utf-8"))
                maps.append({"source_range": [a, b], "material_map": saved["material_map"]})
    else:
        # Bound raw characters as well as serialized size when packing reader requests.
        reader_weights = [max(weight, 3 * len(p["text"])) for weight, p in zip(weights, paragraphs)]
        batches = _batches(reader_weights, starts, min(budget, READER_BYTES))
        maps = await asyncio.gather(*(summarize(paragraphs[a:b], "source_paragraphs", paragraphs[a]["id"],
                                                paragraphs[b - 1]["id"]) for a, b in batches))
    while _size(maps) > budget:
        groups = list(_batches([_size(m) + 2 for m in maps], [], budget))
        if len(groups) == len(maps):
            raise ValueError("Reading summaries exceed the planning budget; increase --context-tokens")
        maps = await asyncio.gather(*(merge(maps[a:b]) for a, b in groups))
    return {"source_maps": maps}


def season_window(season_map, number, season_path):
    ends = [s["end_paragraph"] for s in season_map["seasons"]]
    if not 1 <= number <= len(ends):
        raise ValueError(f"Choose a season within 1–{len(ends)}; see {season_path}")
    return ([0] + ends)[number - 1], ends[number - 1], {
        "season_number": number, "season_count": len(ends), "season_logline": season_map["seasons"][number - 1]["logline"]}


def _season_bounds(result, last):
    ends = [season["end_paragraph"] for season in result["seasons"]]
    if (not ends or ends[-1] != last or any(type(end) is not int or start >= end
                                            for start, end in zip([0] + ends, ends))
            or any(not isinstance(s.get("logline"), str) for s in result["seasons"])):
        raise ValueError("Expected ordered season endpoints covering the book and a logline for each season")
