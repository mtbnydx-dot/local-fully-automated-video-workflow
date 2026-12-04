"""Always deliver script subtitles, refining their timing with usable ASR."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from itertools import count, groupby
import re
import struct
import unicodedata

from PIL import ImageFont

from videopipe.models import Shot, SubtitleConfig
from videopipe.records import write_json


_WIDE = "\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef"
_OPENING = "“‘（《「『【〈〔〖［｛"
_CLOSING = "”’，。、；：？！…—）》」』】〉〕〗］｝"
_CLAUSE_END = _CLOSING + ",.!?;:—"
# Lines break between these units: a word (splitting after '-'/'/'), or one wide character together
# with adjacent punctuation (no closing mark starts a line, no opening mark ends one), plus a trailing space.
_ATOM = re.compile(f"[{_OPENING}]*(?:[^\\s{_WIDE}]+|[{_WIDE}])[{_CLOSING}]* ?")
_PHRASE = re.compile(f".+?(?:[{_CLOSING}]+|[,.!?;:]+(?= |$)|$) *")
_EN_ABBREV = re.compile(r"(?:^|[\s\"'(\[.])(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|No|Inc|Ltd|Co|[A-Za-z])\.$", re.IGNORECASE)
_SRT_CUE = re.compile(r"^(\S+) --> (\S+)\n(.*?)(?=\n\n|\n?\Z)", re.MULTILINE | re.DOTALL)
# WrapStyle 2 keeps the lines laid out here; libass itself only wraps at spaces.
_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{family},{size:.1f},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,{weight},0,0,0,100,100,0,0,1,{outline:.1f},{shadow:.1f},2,{margin},{margin},{bottom},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


@dataclass(frozen=True)
class SubtitleFont:
    family: str
    weight: int
    line_height: float  # libass font size per em
    face: ImageFont.FreeTypeFont  # 1000 px per em, for measuring advances


def extract_dialogue(shots: list[Shot]) -> list[dict]:
    """Read dialogue only; never infer spoken words from scene descriptions."""
    dialogue = []
    offset = 0.0
    for shot in shots:
        for index, match in enumerate(re.finditer(r"<d>(.*?)</d>", shot.prompt, re.DOTALL), start=1):
            content = match.group(1).strip()
            language_match = re.match(r"^\[([^\]]+)\]\s*", content)
            language = language_match.group(1) if language_match else None
            text = content[language_match.end():] if language_match else content
            # These H3 continuity markers are instructions, not spoken words.
            text = re.sub(r"</?(?:scenetrans|cutoff)>", "", text)
            # Collapse blank lines so SRT cue blocks are never split or truncated.
            text = "\n".join(part.strip() for part in text.splitlines() if part.strip())
            if text:
                dialogue.append({"shot_id": shot.id, "dialogue_index": index,
                                 "language": language, "text": text,
                                 "shot_start": offset, "shot_end": offset + shot.duration})
        offset += shot.duration
    return dialogue


def create_subtitles(shots: list[Shot], transcript: dict, output_dir: Path) -> dict:
    """ASR supplies timing, not permission to include a scripted line."""
    dialogue = extract_dialogue(shots)
    units = _timestamped_units(transcript.get("segments", [])) if transcript.get("status") == "complete" else []
    lines = []
    for _, group in groupby(dialogue, key=lambda line: line["shot_id"]):
        lines.extend(_time_shot(list(group), units))
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "episode.srt"
    cues = [f"{index}\n{_srt_time(line['start'])} --> {_srt_time(line['end'])}\n{line['text']}\n"
            for index, line in enumerate(lines, start=1)]
    path.write_text("\n".join(cues), encoding="utf-8")
    matched = [line for line in lines if line["timing"] == "asr"]
    fallback = [line for line in lines if line["timing"] == "script"]
    result = {"status": "complete" if lines else "no_dialogue", "path": str(path),
              "timing": ("mixed" if matched else "script") if fallback else ("asr" if matched else "none"),
              "matched": matched, "fallback": fallback}
    write_json(output_dir / "subtitles.json", result)
    return result


def subtitle_font(config: SubtitleConfig) -> SubtitleFont:
    """Select the configured face; a collection file holds one face per family."""
    for index in count():
        try:
            face = ImageFont.truetype(str(config.font_path), 1000, index=index)
        except OSError:
            raise ValueError(f"{config.font_path} has no font family {config.font!r}") from None
        if config.font in (None, face.getname()[0]):
            line_height, weight = _libass_metrics(config.font_path, index)
            return SubtitleFont(face.getname()[0], weight, line_height, face)


def write_ass(srt: Path, target: Path, config: SubtitleConfig, width: int, height: int) -> Path:
    """Lay SRT cues out for burning: large, centred, inside the lower third, at most max_lines lines each."""
    font = subtitle_font(config)
    em = config.size * height
    margin = round(width * 0.1)
    events = []
    for start, end, text in _read_srt(srt):
        if not text.strip() or end <= start:
            continue
        cues = _wrap(text, lambda line: font.face.getlength(line) * em / 1000, width - 2 * margin, config.max_lines)
        weights = [max(1, len("".join(lines).replace(" ", ""))) for lines in cues]
        total = sum(weights)
        elapsed = 0
        for lines, weight in zip(cues, weights):
            cue_start = start + (end - start) * elapsed / total
            elapsed += weight
            cue_end = start + (end - start) * elapsed / total
            body = r"\N".join(_escape_ass(line) for line in lines)
            events.append(f"Dialogue: 0,{_ass_time(cue_start)},{_ass_time(cue_end)},Default,,0,0,0,,{body}\n")
    size = em * font.line_height
    # Lines stack upward from the bottom margin; a full max_lines block reaches the top of the lower third.
    header = _ASS_HEADER.format(width=width, height=height, family=font.family, size=size, weight=font.weight,
                                outline=em * 0.08, shadow=em * 0.03, margin=margin,
                                bottom=max(0, round(height / 3 - config.max_lines * size)))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(header + "".join(events), encoding="utf-8")
    return target


def _time_shot(lines: list[dict], units: list[dict]) -> list[dict]:
    shot_start, shot_end = lines[0]["shot_start"], lines[-1]["shot_end"]
    matches = _align_shot(lines, units, shot_start, shot_end)
    timed, cursor = [], shot_start
    for line, match in zip(lines, matches):
        if match:
            start = max(match[0], shot_start, cursor)
            end = min(match[1], shot_end)
            if end - start >= 0.001:
                timed.append({**line, "start": start, "end": end, "timing": "asr"})
                cursor = end
                continue
        timed.append(dict(line))
    anchors = [-1, *(i for i, line in enumerate(timed) if "start" in line), len(timed)]
    for left, right in zip(anchors, anchors[1:]):
        if right == left + 1:
            continue
        start = timed[left]["end"] if left >= 0 else shot_start
        end = timed[right]["start"] if right < len(timed) else shot_end
        if end - start < 0.001 * (right - left - 1):
            # If an observed line fills the shot, use one coherent coarse timeline.
            return _script_times(lines, shot_start, shot_end)
        timed[left + 1:right] = _script_times(lines[left + 1:right], start, end)
    return timed


def _script_times(lines: list[dict], start: float, end: float) -> list[dict]:
    weights = [_speech_weight(line["text"]) for line in lines]
    total, elapsed, timed = sum(weights), 0.0, []
    for line, weight in zip(lines, weights):
        timed.append({**line, "start": start + (end - start) * elapsed / total,
                      "end": start + (end - start) * (elapsed + weight) / total, "timing": "script"})
        elapsed += weight
    return timed


def _speech_weight(text: str) -> float:
    tokens = _normalized(text)
    if not tokens:
        return 1.0
    # One CJK ideograph is roughly one syllable (~3 Latin letters).
    return sum(1.0 if len(token) == 1 and "\u3400" <= token <= "\ufaff" else max(1.0, len(token) / 3.0)
               for token in tokens)


def _normalized(text: str) -> tuple[str, ...]:
    text = unicodedata.normalize("NFKC", text).casefold()
    # Chinese ASR word boundaries vary; compare ideographs individually while
    # preserving word boundaries in alphabetic languages ("a part" != "apart").
    cjk = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    return tuple(re.findall(f"[{cjk}]|[^\\W_{cjk}]+", text))


def _timestamped_units(segments: list[dict]) -> list[dict]:
    # ASR validates text and timestamp fields once at its subprocess boundary.
    units = []
    for segment in segments:
        items = segment.get("words") or [segment]
        for item in items:
            text = item.get("word", item.get("text", ""))
            normalized = _normalized(text)
            if not normalized:
                continue
            units.append({"start": item["start"], "end": item["end"],
                          "text": normalized})
    return sorted(units, key=lambda item: (item["start"], item["end"]))


def _align_shot(lines: list[dict], units: list[dict], shot_start: float, shot_end: float) -> list[tuple[float, float] | None]:
    eligible = [item for item in units if item["end"] > shot_start and item["start"] < shot_end]
    if not eligible:
        return [None] * len(lines)
    asr_tokens: list[tuple[str, float, float]] = []
    for item in eligible:
        count = len(item["text"])
        span = item["end"] - item["start"]
        for index, token in enumerate(item["text"]):
            token_start = item["start"] + span * index / count
            token_end = item["start"] + span * (index + 1) / count
            asr_tokens.append((token, token_start, token_end))
    script_tokens: list[str] = []
    spans: list[tuple[int, int]] = []
    for line in lines:
        start_index = len(script_tokens)
        script_tokens.extend(_normalized(line["text"]))
        spans.append((start_index, len(script_tokens)))
    if not script_tokens:
        return [None] * len(lines)

    opcodes = SequenceMatcher(None, script_tokens, [token for token, _, _ in asr_tokens], autojunk=False).get_opcodes()
    results: list[tuple[float, float] | None] = []
    for s_start, s_end in spans:
        length = s_end - s_start
        if length == 0:
            results.append(None)
            continue
        equal_count = 0
        eq_positions: list[int] = []
        edge_positions: list[int] = []
        for tag, i1, i2, j1, j2 in opcodes:
            ov_i1, ov_i2 = max(i1, s_start), min(i2, s_end)
            if ov_i1 >= ov_i2:
                continue
            if tag == "equal":
                equal_count += ov_i2 - ov_i1
                eq_positions.extend((j1 + (ov_i1 - i1), j1 + (ov_i2 - i1) - 1))
                edge_positions.extend((j1 + (ov_i1 - i1), j1 + (ov_i2 - i1) - 1))
            elif tag == "replace":
                ov_len = ov_i2 - ov_i1
                r_j1 = j1 + round((ov_i1 - i1) * (j2 - j1) / (i2 - i1))
                r_j2 = j1 + round((ov_i2 - i1) * (j2 - j1) / (i2 - i1))
                if r_j1 < r_j2 and (r_j2 - r_j1) <= ov_len + 1:
                    edge_positions.extend((r_j1, r_j2 - 1))
        if not eq_positions:
            results.append(None)
            continue
        # Short 1-2 token lines require exact matching; longer lines allow minor ASR typos/homophones.
        if length <= 2 and equal_count < length:
            results.append(None)
            continue
        a_start, a_end = min(edge_positions), max(edge_positions) + 1
        span_len = a_end - a_start
        if length > 2 and (equal_count / length < 0.6 or 2 * equal_count / (length + span_len) < 0.6):
            # Retry with the tighter equal-only bounds in case a boundary replacement stretched the span.
            a_start, a_end = min(eq_positions), max(eq_positions) + 1
            span_len = a_end - a_start
            if equal_count / length < 0.6 or 2 * equal_count / (length + span_len) < 0.6:
                results.append(None)
                continue
        results.append((asr_tokens[a_start][1], asr_tokens[a_end - 1][2]))
    return results


def _srt_time(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def _read_srt(path: Path) -> list[tuple[float, float, str]]:
    return [(_srt_seconds(start), _srt_seconds(end), text)
            for start, end, text in _SRT_CUE.findall(path.read_text(encoding="utf-8"))]


def _srt_seconds(stamp: str) -> float:
    hours, minutes, seconds = stamp.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _ass_time(seconds: float) -> str:
    centiseconds = round(seconds * 100)
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02}:{centiseconds // 100 % 60:02}.{centiseconds % 100:02}"


def _escape_ass(text: str) -> str:
    # Zero-width space neutralizes \N/\n/\h escapes in libass without rendering a second backslash.
    return text.replace("\\", "\\\u200b").replace("{", r"\{").replace("}", r"\}")


def _phrases(text: str) -> list[str]:
    merged: list[str] = []
    for fragment in _PHRASE.findall(" ".join(text.split())):
        if merged and _EN_ABBREV.search(merged[-1].rstrip()):
            merged[-1] += fragment
        else:
            merged.append(fragment)
    return merged


def _wrap(text: str, measure, width: float, max_lines: int) -> list[list[str]]:
    """Pack whole phrases into cues of at most max_lines lines; split a phrase only when it alone is longer."""
    cues, current = [], ""
    for phrase in _phrases(text):
        if current and len(_lines(current + phrase, measure, width)) > max_lines:
            cues.append(current)
            current = ""
        current += phrase
    cues.append(current)
    groups = []
    for cue in cues:
        lines = _lines(cue, measure, width)
        parts, start = -(-len(lines) // max_lines), 0
        for index in range(parts):
            size = len(lines) // parts + (index < len(lines) % parts)
            groups.append(lines[start:start + size])
            start += size
    return groups


def _lines(text: str, measure, width: float) -> list[str]:
    """Use the fewest lines, then keep them even and break after punctuation."""
    atoms = _ATOM.findall(text)
    # best[end] = (line count, cost, start of the last line) for the first `end` atoms.
    best = [(0, 0.0, 0)] + [None] * len(atoms)
    for end in range(1, len(atoms) + 1):
        for start in range(end - 1, -1, -1):
            line = "".join(atoms[start:end]).rstrip()
            used = measure(line)
            if used > width and end - start > 1:
                break
            if end == len(atoms) or (line[-1] in _CLAUSE_END and not _EN_ABBREV.search(line)):
                break_penalty = 0.0
            elif atoms[end - 1].endswith(" "):
                # Prefer punctuation breaks over mid-clause word breaks in English, while still allowing clean wraps.
                break_penalty = (0.3 * width) ** 2
            else:
                break_penalty = (0.4 * width) ** 2
            cost = best[start][1] + (width - used) ** 2 + break_penalty
            if best[end] is None or (best[start][0] + 1, cost) < best[end][:2]:
                best[end] = (best[start][0] + 1, cost, start)
    lines, end = [], len(atoms)
    while end:
        lines.insert(0, "".join(atoms[best[end][2]:end]).rstrip())
        end = best[end][2]
    return lines


def _libass_metrics(path: Path, index: int) -> tuple[float, int]:
    """libass sizes text by the OS/2 Windows ascent plus descent rather than the em; Pillow reads hhea."""
    data = path.read_bytes()
    base = struct.unpack_from(">I", data, 12 + 4 * index)[0] if data[:4] == b"ttcf" else 0
    entries = struct.unpack_from(">H", data, base + 4)[0]
    tables = {tag: offset for tag, _, offset, _ in struct.iter_unpack(">4sIII", data[base + 12:base + 12 + 16 * entries])}
    units_per_em = struct.unpack_from(">H", data, tables[b"head"] + 18)[0]
    weight = struct.unpack_from(">H", data, tables[b"OS/2"] + 4)[0]
    ascent, descent = struct.unpack_from(">HH", data, tables[b"OS/2"] + 74)
    return (ascent + descent) / units_per_em, weight
