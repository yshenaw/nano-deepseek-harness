"""Opt-in process-local dynamic packages. This is not a security boundary."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from plugins import Tools, tool
from runtime import Context, Fiber, Plugin

NAME = re.compile(r"[a-z][a-z0-9-]{0,47}")


@dataclass(frozen=True)
class Version:
    number: int
    source: str
    digest: str


@dataclass
class Package:
    name: str
    versions: list[Version] = field(default_factory=list)
    current: int | None = None
    running: int | None = None
    fiber: Fiber | None = None


class DynamicPackages:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.packages: dict[str, Package] = {}

    def inspect(self) -> str:
        services = set()
        context: Context | None = self.ctx
        while context:
            services.update(context.services)
            context = context.parent
        return json.dumps(
            {
                "services": sorted(services),
                "tools": sorted(self.ctx.require("tools").items),
                "fibers": [
                    {"name": fiber.plugin.name, "state": fiber.state.value}
                    for fiber in self.ctx.fibers
                ],
                "packages": [
                    {
                        "name": package.name,
                        "versions": len(package.versions),
                        "current": package.current,
                        "running": package.running,
                    }
                    for package in self.packages.values()
                ],
            },
            sort_keys=True,
        )

    def define(self, name: str, source: str) -> str:
        if not NAME.fullmatch(name):
            raise ValueError(f"invalid package name: {name}")
        tree = ast.parse(source, filename=f"<{name}>")
        if not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "apply" for node in tree.body):
            raise ValueError("package must define apply(ctx, config)")
        compile(tree, f"<{name}>", "exec")
        package = self.packages.setdefault(name, Package(name))
        number = len(package.versions) + 1
        digest = hashlib.sha256(source.encode()).hexdigest()[:12]
        package.versions.append(Version(number, source, digest))
        if package.current is None:
            package.current = number
        return f"defined {name}@{number} sha256:{digest}; not running"

    async def run(self, name: str, version: int | None = None) -> str:
        package = self.packages[name]
        target = version or len(package.versions)
        selected = package.versions[target - 1]
        old_version = package.running
        if package.fiber:
            await self.stop(name)
        try:
            namespace: dict[str, Any] = {"tool": tool}
            exec(compile(selected.source, f"<{name}@{target}>", "exec"), namespace)
            plugin = Plugin(
                f"dynamic:{name}@{target}", namespace["apply"], requires=("tools",)
            )
            package.fiber = await self.ctx.mount(plugin)
        except BaseException:
            package.fiber = None
            package.running = None
            if old_version is not None:
                await self.run(name, old_version)
            raise
        package.current = target
        package.running = target
        return f"running {name}@{target}"

    async def stop(self, name: str) -> str:
        package = self.packages[name]
        if package.fiber:
            await self.ctx.unmount(package.fiber)
        package.fiber = None
        package.running = None
        return f"stopped {name}; definition retained"

    async def rollback(self, name: str) -> str:
        package = self.packages[name]
        if package.current is None or package.current <= 1:
            raise ValueError(f"no earlier version for {name}")
        return await self.run(name, package.current - 1)


def mount_dynamic(ctx: Context, _config: dict[str, Any]) -> None:
    packages = DynamicPackages(ctx)
    ctx.provide("dynamic", packages)
    tools: Tools = ctx.require("tools")
    tools.register(tool("runtime_inspect", "Inspect runtime composition.", {}), packages.inspect)
    tools.register(
        tool(
            "package_define",
            "Append an immutable package version without running it.",
            {"name": {"type": "string"}, "source": {"type": "string"}},
        ),
        packages.define,
    )
    tools.register(
        tool("package_run", "Run the latest package version.", {"name": {"type": "string"}}),
        packages.run,
    )
    tools.register(
        tool("package_stop", "Stop a package but retain its definition.", {"name": {"type": "string"}}),
        packages.stop,
    )
    tools.register(
        tool("package_rollback", "Run the previous immutable version.", {"name": {"type": "string"}}),
        packages.rollback,
    )


def factories(_workdir: Path, _root: Path) -> dict[str, Callable[[str, dict], Plugin]]:
    return {
        "dynamic": lambda name, config: Plugin(
            name, mount_dynamic, requires=("tools",), config=config
        )
    }