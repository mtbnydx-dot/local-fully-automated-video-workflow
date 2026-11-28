"""Read the project-level prompt directory in source and installed layouts."""

from pathlib import Path


PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompt"


def template_text(path: Path, overrides: dict[str, str] | None = None) -> str:
    if overrides:
        key = str(path.relative_to(PROMPT_DIR.parent))
        if key in overrides:
            return overrides[key]
    return path.read_text(encoding="utf-8")


def load_prompt(name: str, *, overrides: dict[str, str] | None = None, **values: object) -> str:
    template = template_text(PROMPT_DIR / name, overrides).strip()
    return template.format(**values) if values else template
