#!/usr/bin/env python3
"""Compose the profile, then drive the agent service."""

import argparse
import asyncio
import json
from pathlib import Path

from agents import factories as agent_factories
from dynamic import factories as dynamic_factories
from extensions import factories as extension_factories
from plugins import factories
from runtime import Context, State

ROOT = Path(__file__).resolve().parent


async def compose(profile: Path, workdir: Path) -> Context:
    ctx = Context()
    available = (
        factories(workdir, ROOT)
        | extension_factories(workdir, ROOT)
        | agent_factories(workdir, ROOT)
        | dynamic_factories(workdir, ROOT)
    )
    for entry in json.loads(profile.read_text(encoding="utf-8")):
        factory = available[entry["plugin"]]
        await ctx.mount(factory(entry["id"], entry.get("config", {})))
    pending = [fiber.plugin.name for fiber in ctx.fibers if fiber.state is State.PENDING]
    if pending:
        await ctx.close()
        raise RuntimeError(f"plugins waiting for missing services: {', '.join(pending)}")
    return ctx


async def run(args: argparse.Namespace) -> None:
    ctx = await compose(args.profile.resolve(), args.workdir.resolve())
    try:
        if args.dump_plugins:
            for fiber in ctx.fibers:
                requires = ", ".join(fiber.plugin.requires) or "none"
                print(f"{fiber.plugin.name}: {fiber.state.value} (requires: {requires})")
            return
        agent = ctx.require("agent")
        if args.prompt:
            print(f"\n{await agent.run(' '.join(args.prompt))}")
            return
        print("Welcome to nano-deepseek-harness. Type exit to quit.\n")
        while True:
            query = input("You: ").strip()
            if query.lower() in {"", "exit", "quit"}:
                return
            print(f"\nAgent: {await agent.run(query)}\n")
    finally:
        await ctx.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt", nargs="*")
    parser.add_argument("--workdir", type=Path, default=Path.cwd())
    parser.add_argument("--profile", type=Path, default=ROOT / "profile.json")
    parser.add_argument("--dump-plugins", action="store_true")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
