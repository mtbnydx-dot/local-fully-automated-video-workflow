from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .batch import parse_episode_range
from .llm import DEFAULT_CONCURRENCY, DEFAULT_ENDPOINT, DEFAULT_KEY_NAME, DEFAULT_MAX_TOKENS, DEFAULT_MODEL, GLMClient, load_key
from .long_pipeline import run_long
from .reading import CONTEXT_TOKENS


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate drama packages using an Ark language model")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--key-name", help="Default: DEEPSEEK-KEY; GLMKEY for glm models")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--episodes", type=int, help="Fixed episode count (default: planned from the story)")
    parser.add_argument("--only-episodes", type=parse_episode_range, metavar="RANGE",
                        help="Write the selected episodes, e.g. ep01-ep10,ep15 (default: all planned episodes)")
    parser.add_argument("--long-form", "--long", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--long-review", choices=("off", "report"), default="off",
                        help="Long-form: optional one-pass LLM reports, without automatic rewriting (default: off)")
    parser.add_argument("--episode-minutes", type=float, help="Fixed target minutes per episode (default: planned per episode)")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--chapters", nargs=2, type=int, metavar=("FIRST", "LAST"),
                       help="Use this inclusive range of chapters (numbered in source order)")
    scope.add_argument("--whole-book", nargs="?", type=int, const=1, metavar="SEASON",
                       help="Plan seasons from the whole book, then produce the selected season (default: 1)")
    parser.add_argument("--context-tokens", type=int, default=CONTEXT_TOKENS,
                        help="Model context window used to budget reading and planning inputs")
    parser.add_argument("--delivery", type=Path, help="Long-form handoff directory, e.g. /data/season")
    parser.add_argument("--stop-after", choices=("reading", "season", "openings", "plans", "drafts", "review", "exported"), help="Save the selected long-form stage and exit")
    parser.add_argument("--rerun-stage", action="store_true", help="Recompute the --stop-after stage for the selected episodes")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY,
                        help=f"Maximum simultaneous model requests (default: {DEFAULT_CONCURRENCY})")
    parser.add_argument("--reasoning-effort", choices=("low", "high", "max"), default="high")
    parser.add_argument("--review-reasoning-effort", choices=("low", "high", "max"),
                        help="Defaults to --reasoning-effort")
    parser.add_argument("--temperature", type=float, help="Override the sampling temperature for the selected stage")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS,
                        help=f"Per-call budget shared by thinking and final output (default: {DEFAULT_MAX_TOKENS})")
    parser.add_argument("--production-config", type=Path)
    parser.add_argument("--prompt-overrides", type=Path, help="JSON mapping of repository template paths to task-specific prompt text")
    parser.add_argument("--notes", type=Path, help="Optional source-specific editorial notes")
    args = parser.parse_args()
    if args.rerun_stage and not args.stop_after:
        parser.error("--rerun-stage requires --stop-after")
    if args.concurrency < 1 or args.max_tokens < 1:
        parser.error("concurrency and max-tokens must be positive")
    key_name = args.key_name or ("GLMKEY" if args.model.startswith("glm") else DEFAULT_KEY_NAME)

    async def execute() -> None:
        client = GLMClient(load_key(args.env, key_name), args.output / "api", args.endpoint,
                           args.model, args.concurrency, args.reasoning_effort,
                           max_tokens=args.max_tokens)
        overrides = json.loads(args.prompt_overrides.read_text()) if args.prompt_overrides else None
        client.prompt_overrides = overrides
        try:
            result = await run_long(
                args.source, args.output, client, episode_count=args.episodes, episode_minutes=args.episode_minutes,
                only_episodes=args.only_episodes,
                chapters=args.chapters, whole_book_season=args.whole_book, context_tokens=args.context_tokens,
                production_config=args.production_config, notes_path=args.notes, delivery=args.delivery,
                stop_after=args.stop_after, rerun_stage=args.rerun_stage, review_reasoning_effort=args.review_reasoning_effort,
                long_review=args.long_review, prompt_overrides=overrides, temperature=args.temperature,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            await client.close()

    asyncio.run(execute())
