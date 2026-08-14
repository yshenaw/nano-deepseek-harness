"""Scoped presets and local subagent delegation."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from plugins import (
    AgentLoop,
    Prompt,
    Session,
    Tools,
    Workspace,
    coding_tools,
    tool,
)
from runtime import Context, Plugin

PRESETS = {
    "researcher": "Investigate the task using read_file. Return concise evidence and do not edit files.",
    "worker": "Complete the delegated coding task with the available tools and verify the result.",
}


class Subagents:
    def __init__(self, parent: Context, workdir: Path) -> None:
        self.parent = parent
        self.workdir = workdir
        self.children: dict[str, Context] = {}

    async def context(self, preset: str) -> Context:
        if preset not in PRESETS:
            raise KeyError(f"unknown preset: {preset}")
        if preset in self.children:
            return self.children[preset]
        child = self.parent.child()
        try:
            await child.mount(
                Plugin(
                    "session",
                    lambda ctx, _: ctx.provide(
                        "session",
                        Session(self.workdir / ".nano" / "subagents" / f"{preset}.jsonl"),
                    ),
                )
            )
            await child.mount(
                Plugin("prompt", lambda ctx, _: ctx.provide("prompt", Prompt(ctx)))
            )
            await child.mount(
                Plugin("tools", lambda ctx, _: ctx.provide("tools", Tools(ctx)))
            )
            await child.mount(
                Plugin(
                    "instructions",
                    lambda ctx, _: ctx.require("prompt").register(
                        "preset", PRESETS[preset], 0
                    ),
                    ("prompt",),
                )
            )
            await child.mount(
                Plugin(
                    "preset-tools",
                    readonly_tools if preset == "researcher" else coding_tools,
                    ("tools", "workspace")
                    if preset == "researcher"
                    else ("tools", "workspace", "shell"),
                )
            )
            await child.mount(
                Plugin(
                    "agent-loop",
                    lambda ctx, _: ctx.provide("agent", AgentLoop(ctx)),
                    ("session", "prompt", "tools", "model"),
                )
            )
        except BaseException:
            await child.close()
            raise
        self.children[preset] = child
        return child

    async def run(self, preset: str, task: str) -> str:
        child = await self.context(preset)
        return await child.require("agent").run(task)

    async def close(self) -> None:
        for child in reversed(tuple(self.children.values())):
            await child.close()
        self.children.clear()


def readonly_tools(ctx: Context, _config: dict[str, Any]) -> None:
    tools: Tools = ctx.require("tools")
    workspace: Workspace = ctx.require("workspace")
    tools.register(
        tool("read_file", "Read a UTF-8 file in the workspace.", {"path": {"type": "string"}}),
        workspace.read,
    )


def mount_subagents(ctx: Context, _config: dict[str, Any], workdir: Path) -> None:
    subagents = Subagents(ctx, workdir)
    ctx.provide("subagents", subagents)
    ctx.effect(subagents.close)
    ctx.require("tools").register(
        tool(
            "delegate",
            "Delegate a task to a scoped subagent.",
            {
                "preset": {"type": "string", "enum": sorted(PRESETS)},
                "task": {"type": "string"},
            },
        ),
        subagents.run,
    )


def factories(workdir: Path, _root: Path) -> dict[str, Callable[[str, dict], Plugin]]:
    return {
        "subagents": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: mount_subagents(ctx, cfg, workdir),
            requires=("tools", "model", "workspace"),
            config=config,
        )
    }