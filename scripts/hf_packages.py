"""Transfer DramaFlow script packages and collected videos through a Hugging Face dataset."""

import argparse
import json
import os
import shlex
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from huggingface_hub import CommitOperationAdd, HfApi, RepoFolder, get_token, hf_hub_download
from huggingface_hub.errors import EntryNotFoundError

from scriptpipe.llm import env_file_value
from videopipe.inputs import load_package

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPO = "OneJz/SD111"


def hub_token():
    env = ROOT / ".env"
    return (os.environ.get("HF_TOKEN", "").strip() or env_file_value(env, "HF-TOKEN")
            or env_file_value(env, "HF_TOKEN") or get_token())


def task_name(value: str) -> str:
    name = value.strip()
    if not name or name in {".", ".."} or Path(name).name != name or "\\" in name:
        raise ValueError("任务名须为单个目录名")
    return name


def push_package(package_dir: Path, *, task_id: str | None = None, repo: str = DEFAULT_REPO,
                 overwrite: bool = False, dry_run: bool = False) -> dict:
    task_id = task_id or task_name(Path(os.path.abspath(package_dir)).name)
    root = package_dir.resolve()
    info, links = inspect_package(root)
    folder = f"packages/{task_id}"
    if dry_run:
        return {"repo": repo, "paths": [f"{folder}/package.tar", f"{folder}/manifest.json"],
                "episode_count": len(info["episode_ids"]), "estimated_size_bytes": estimate_size(root, links)}

    api = HfApi(token=hub_token())
    if not overwrite and api.get_paths_info(repo, folder, repo_type="dataset"):
        raise ValueError(f"{repo}/{folder} 已存在，覆盖时请指定 --overwrite")
    with TemporaryDirectory() as temporary:
        archive = Path(temporary) / "package.tar"
        write_archive(archive, root, task_id, links)
        manifest = {"task_id": task_id, **info, "size_bytes": archive.stat().st_size,
                    "created_at": datetime.now(timezone.utc).isoformat()}
        operations = [
            CommitOperationAdd(path_in_repo=f"{folder}/package.tar", path_or_fileobj=archive),
            CommitOperationAdd(path_in_repo=f"{folder}/manifest.json",
                               path_or_fileobj=(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()),
        ]
        api.create_commit(repo, repo_type="dataset", operations=operations, commit_message=f"Upload package {task_id}")
    return {**manifest, "url": f"{api.endpoint}/datasets/{repo}/tree/main/{quote(folder)}"}


def inspect_package(root: Path) -> tuple[dict, dict[Path, Path]]:
    overview = json.loads((root / "overview.json").read_text(encoding="utf-8"))
    episodes = overview["episodes"]
    if not episodes:
        raise ValueError("overview.json 中没有剧集")
    links = {}
    shots = 0
    for ep in episodes:
        package = root / ep["package"]
        shots += len(load_package(package).shots)
        slots = package.parent / "image_slots.json"
        if slots.is_file():
            for slot in json.loads(slots.read_text(encoding="utf-8"))["slots"]:
                if slot.get("source_path"):
                    source = (package.parent / slot["source_path"]).resolve()
                    if source.is_relative_to(root / "assets/review") and source.is_file():
                        local = (package.parent / slot["path"]).relative_to(root)
                        links[local] = source.relative_to(root)
    return {"title": overview.get("title", root.name), "episode_ids": [e["id"] for e in episodes],
            "shot_count": shots}, links


def write_archive(path: Path, root: Path, task_id: str, links: dict[Path, Path]) -> None:
    def link_review_image(member):
        source = links.get(Path(member.name).relative_to(task_id))
        if source is not None:
            member.type = tarfile.LNKTYPE
            member.linkname = (Path(task_id) / source).as_posix()
            member.size = 0
        return member

    # tarfile.add visits sorted children, so assets/ is written before links in episodes/.
    with tarfile.open(path, "w", dereference=True) as archive:
        archive.add(root, arcname=task_id, filter=link_review_image)


def estimate_size(root: Path, links: dict[Path, Path]) -> int:
    block = tarfile.BLOCKSIZE
    size = 3 * block  # Root header and two end blocks, excluding optional PAX headers.
    for path in root.rglob("*"):
        size += block
        if path.relative_to(root) not in links and path.is_file():
            size += (path.stat().st_size + block - 1) // block * block
    return (size + tarfile.RECORDSIZE - 1) // tarfile.RECORDSIZE * tarfile.RECORDSIZE


def list_tasks(repo: str = DEFAULT_REPO) -> dict[str, str]:
    api = HfApi(token=hub_token())

    def folders(prefix):
        try:
            entries = api.list_repo_tree(repo, prefix, repo_type="dataset")
            return {Path(entry.path).name for entry in entries if isinstance(entry, RepoFolder)}
        except EntryNotFoundError:
            return set()

    packages, videos = folders("packages"), folders("videos")
    return {name: "done" if name in videos else "pending" for name in sorted(packages | videos)}


def pull_package(task_id: str, output: Path, repo: str = DEFAULT_REPO) -> Path:
    path = hf_hub_download(repo, f"packages/{task_id}/package.tar", repo_type="dataset", token=hub_token())
    with tarfile.open(path, "r:") as archive:
        archive.extractall(output, filter="data")
    return output / task_id


def push_video(delivery_dir: Path, task_id: str, repo: str = DEFAULT_REPO) -> str:
    if not delivery_dir.is_dir():
        raise FileNotFoundError(delivery_dir)
    api = HfApi(token=hub_token())
    folder = f"videos/{task_id}"
    if api.get_paths_info(repo, folder, repo_type="dataset"):
        raise ValueError(f"成片目录 {repo}/{folder} 已存在")
    api.upload_folder(repo_id=repo, repo_type="dataset", folder_path=delivery_dir, path_in_repo=folder,
                      commit_message=f"Upload videos {task_id}")
    return f"{api.endpoint}/datasets/{repo}/tree/main/{quote(folder)}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    push = sub.add_parser("push", help="上传独立剧本包")
    push.add_argument("package_dir", type=Path)
    push.add_argument("--task-id", type=task_name)
    push.add_argument("--overwrite", action="store_true")
    push.add_argument("--dry-run", action="store_true")
    listing = sub.add_parser("list", help="列出待制作和已完成任务")
    pull = sub.add_parser("pull", help="下载并解压剧本包")
    selection = pull.add_mutually_exclusive_group(required=True)
    selection.add_argument("task_id", nargs="?", type=task_name)
    selection.add_argument("--pending", action="store_true")
    pull.add_argument("--output", type=Path, required=True)
    video = sub.add_parser("push-video", help="上传 videopipe collect 的成片目录")
    video.add_argument("delivery_dir", type=Path)
    video.add_argument("--task-id", type=task_name, required=True)
    for command in (push, listing, pull, video):
        command.add_argument("--repo", default=DEFAULT_REPO)
    args = parser.parse_args()
    try:
        if args.command == "push":
            result = push_package(args.package_dir, task_id=args.task_id, repo=args.repo,
                                  overwrite=args.overwrite, dry_run=args.dry_run)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "list":
            for name, status in list_tasks(args.repo).items():
                print(f"{status}\t{name}")
        elif args.command == "pull":
            names = [args.task_id]
            if args.pending:
                names = [name for name, status in list_tasks(args.repo).items() if status == "pending"]
                if not names:
                    print("没有待拉取的剧本包")
            for name in names:
                directory = pull_package(name, args.output, args.repo)
                print(shlex.join(["videopipe", "run-season", str(directory), "--output", f"runs/videopipe/{name}"]))
        else:
            print(push_video(args.delivery_dir, args.task_id, args.repo))
    except (OSError, ValueError, KeyError, EntryNotFoundError, tarfile.TarError) as exc:
        print(f"hf_packages: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
