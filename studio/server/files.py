"""Studio's on-disk locations and the small set of editable repository files."""
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from scriptpipe.llm import write_json

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "runs/studio"
BACKUPS = Path(__file__).parent / "prompt_backups"
DATA_DIRS = tuple(ROOT / name for name in ("runs", "projects", "materials", "deliveries", "examples"))
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def now():
    return datetime.now(timezone.utc).isoformat()


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def read(path, default=None):
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


@lru_cache(maxsize=32)
def _manifest(path, modified):
    return read(path)


def manifest(path):
    # Production manifests are several MB and are reused across requests.
    return _manifest(path, path.stat().st_mtime_ns) if path.is_file() else {}


def text_file(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def project_file(value, extensions):
    path = (ROOT / value).resolve()
    if path.suffix.lower() not in extensions or not any(path.is_relative_to(base) for base in DATA_DIRS):
        raise ValueError("请选择仓库 runs、projects、materials、deliveries 或 examples 中的对应文件")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def media(path, label, asset_ids=()):
    path = Path(path)
    return {"path": str(path), "label": label, "assetIds": list(asset_ids),
            "url": "/api/media?" + urlencode({"path": str(path), "v": path.stat().st_mtime_ns}) if path.is_file() else ""}


def template_paths():
    paths = [ROOT / "skills/short-drama-writing/SKILL.md",
             *sorted((ROOT / "prompt/script").glob("*.txt")), *sorted((ROOT / "prompt/image").glob("*.txt"))]
    return {str(path.relative_to(ROOT)): path for path in paths}


def templates():
    result = []
    for name, path in template_paths().items():
        content = text_file(path)
        first = next(iter(sorted(BACKUPS.glob("*/" + name))), None)
        result.append({"path": name, "content": content, "original": text_file(first) if first else content})
    return result


def save_template(name, content):
    path = template_paths().get(name)
    if not path:
        raise ValueError("未知的 Prompt 模板")
    previous = path.read_text(encoding="utf-8")
    if previous != content:
        backup = BACKUPS / datetime.now().strftime("%Y%m%d-%H%M%S-%f") / name
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(previous, encoding="utf-8")
        pending = path.with_suffix(path.suffix + ".tmp")
        pending.write_text(content, encoding="utf-8")
        pending.replace(path)
