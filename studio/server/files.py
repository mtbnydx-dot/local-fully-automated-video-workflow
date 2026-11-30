"""Studio's on-disk locations and the small set of editable repository files."""
import json
import os
from tempfile import NamedTemporaryFile
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image
from scriptpipe.llm import write_json

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "runs/studio"
BACKUPS = Path(__file__).parent / "prompt_backups"
TEXT_EXTENSIONS = {".md", ".txt"}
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


def relative(path):
    return os.path.relpath(path, ROOT) if path else ""


def repo_path(value):
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("路径超出服务器仓库目录")
    return path


def project_file(value, extensions):
    path = repo_path(value)
    if path.suffix.lower() not in extensions:
        raise ValueError("请选择 " + "、".join(sorted(extensions)) + " 文件")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def browse(value, suffixes):
    directory = repo_path(value)
    if not directory.is_dir():
        raise FileNotFoundError(directory)
    folders, files = [], []
    for path in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
        if path.name.startswith(".") or (path.is_symlink() and not path.resolve().is_relative_to(ROOT)):
            continue
        is_dir = path.is_dir()
        if not is_dir and suffixes and path.suffix.lower() not in suffixes:
            continue
        stat = path.stat()
        (folders if is_dir else files).append(dict(name=path.name, relPath=relative(path), size=stat.st_size, modified=iso(stat.st_mtime)))
    crumbs = [{"name": "仓库根目录", "relPath": "."}]
    for parent in reversed([directory, *directory.parents]):
        if parent != ROOT and parent.is_relative_to(ROOT):
            crumbs.append({"name": parent.name, "relPath": relative(parent)})
    return dict(relPath=relative(directory), breadcrumbs=crumbs, directories=folders, files=files)


def media(path, label, asset_ids=(), original=None):
    path = Path(path)
    rel = relative(path)
    url = "/api/media?" + urlencode({"path": rel, "v": path.stat().st_mtime_ns}) if path.is_file() else ""
    info = {"path": str(path), "relPath": rel, "label": label, "assetIds": list(asset_ids),
            "url": url, "thumbUrl": url + "&w=480&fmt=webp" if url else ""}
    if original:
        info.update(originalUrl="/api/media?" + urlencode({"path": relative(original), "v": original.stat().st_mtime_ns}),
                    originalRelPath=relative(original))
    return info


def thumbnail(path, width):
    dest = STORE / "_thumbs" / path.parent.relative_to(ROOT) / f"{path.name}.{width}.{path.stat().st_mtime_ns}.webp"
    if not dest.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(path) as img, NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
            height = max(1, round(img.height * width / img.width))
            img.thumbnail((width, height), Image.Resampling.LANCZOS)
            img.save(temp, format="WEBP", quality=80)
        Path(temp.name).replace(dest)
    return dest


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
