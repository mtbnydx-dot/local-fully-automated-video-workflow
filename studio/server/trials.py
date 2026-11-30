import json
import shutil
import subprocess
import time
from typing import Literal

from scripts.prepare_codex_image_jobs import _codex_bin
from scriptpipe.llm import DEFAULT_KEY_NAME, GLMClient, load_key
from .files import IMAGE_EXTENSIONS, ROOT, STORE, media, project_file, read, relative, text_file, write_json
from .jobs import image_config, single_image
from .schema import CodexOptions, GptOptions, ImageTrial, ScriptTrial, settings


def codex_status():
    binary = shutil.which(_codex_bin())
    if not binary:
        return {"available": False, "loggedIn": False, "message": "服务器未找到 codex 命令"}
    version = subprocess.run([binary, "--version"], capture_output=True, text=True)
    login = subprocess.run([binary, "login", "status"], capture_output=True, text=True)
    return {"available": version.returncode == 0, "version": version.stdout.strip(), "binary": binary,
            "loggedIn": login.returncode == 0, "message": (login.stdout + login.stderr).strip()}


async def script_trial(data: ScriptTrial):
    directory = STORE / "_dry_run" / f"script-{time.time_ns()}"
    started = time.monotonic()
    try:
        key = load_key(ROOT / ".env", "GLMKEY" if data.model.startswith("glm") else DEFAULT_KEY_NAME)
        client = GLMClient(key, directory, model=data.model, concurrency=1,
                           reasoning_effort=data.reasoning_effort, max_tokens=data.max_tokens)
        try:
            user = data.user if isinstance(data.user, str) else json.dumps(data.user, ensure_ascii=False)
            response = await client.complete("trial", data.system, user, temperature=data.temperature, raw_text=True)
        finally:
            await client.close()
        result = script_result(directory, response)
    except Exception as exc:
        result = dict(error=str(exc), elapsedSeconds=round(time.monotonic()-started, 2), relPath=relative(directory))
    write_json(directory / "result.json", result)
    return result


def script_result(directory, response):
    return dict(text=response["content"], usage=response["usage"], reasoningChars=response["reasoning_characters"],
                elapsedSeconds=response["elapsed_seconds"], relPath=relative(directory))


def image_result(directory, provider, state):
    result = {"relPath": relative(directory)}
    if state.get("error"):
        result["error"] = state["error"]
    elif (directory / "output.png").is_file():
        result.update(image=media(directory / "output.png", "试跑原图"), requestId=state.get("request_id"), usage=state.get("usage", {}))
    if provider == "codex":
        worker = directory / "image/cli_workers/worker_01"
        result.update(command=text_file(worker / "command.sh"), log=text_file(worker / "stderr.log")
                      + text_file(worker / "events.jsonl")[-12000:] + text_file(worker / "result.md"))
    return result


def last_trial(provider: Literal["script", "codex", "gpt"]):
    for directory in sorted((STORE / "_dry_run").glob(provider + "-*"), reverse=True):
        if saved := read(directory / "result.json"):
            return saved
        if provider == "script":
            if response := next(directory.glob("*.response.json"), None):
                return script_result(directory, read(response))
        elif report := read(directory / "image/report.json"):
            state = read(directory / "image/state.json")["tasks"]["trial"]
            return image_result(directory, provider, state) | {"elapsedSeconds": report["elapsed_seconds"]}
    return None


def image_trial(data: ImageTrial):
    options = settings()
    if data.provider == "codex":
        options.codex = CodexOptions(model=data.model, effort=data.effort, jobs_per_worker=1)
    else:
        width, height = map(int, data.size.split("x"))
        options.gpt = GptOptions(**(options.gpt.model_dump() | {"model": data.model, "quality": data.quality,
            "complexity": data.complexity, "native_width": width, "native_height": height}))
        if len(data.references) > options.gpt.max_reference_images:
            raise ValueError("参考图数量超出 GPT Image 配置上限")
    config = image_config(data.provider, options)
    paths = [project_file(p, IMAGE_EXTENSIONS) for p in data.references]
    directory = STORE / "_dry_run" / f"{data.provider}-{time.time_ns()}"
    started = time.monotonic()
    try:
        state = single_image(directory, directory, "trial", data.prompt, paths, config,
                             options.codex if data.provider == "codex" else None)
    except Exception as exc:
        state = {"error": str(exc)}
    result = image_result(directory, data.provider, state)
    result["elapsedSeconds"] = round(time.monotonic()-started, 2)
    write_json(directory / "result.json", result)
    return result
