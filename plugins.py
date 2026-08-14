"""Every part of the coding agent is mounted through the same plugin protocol."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from azure_api import create_client, deployment
from runtime import Context, Plugin, resolve


class Session:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.events: list[dict[str, Any]] = []
        if path and path.exists():
            self.events = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if [event["seq"] for event in self.events] != list(range(len(self.events))):
                raise ValueError("session log sequence is not contiguous")

    def append(self, kind: str, data: dict[str, Any]) -> dict[str, Any]:
        event = {
            "seq": len(self.events),
            "time": time.time(),
            "type": kind,
            "data": json.loads(json.dumps(data)),
        }
        self.events.append(event)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def messages(self, through_seq: int | None = None) -> list[dict[str, Any]]:
        events = self.events if through_seq is None else self.events[: through_seq + 1]
        messages = []
        start = 0
        summaries = [event for event in events if event["type"] == "history/summary"]
        if summaries:
            summary = summaries[-1]
            start = summary["data"]["through_seq"] + 1
            messages.append(
                {
                    "role": "user",
                    "content": "<conversation_summary>\n"
                    + summary["data"]["content"]
                    + "\n</conversation_summary>",
                }
            )
        for event in events[start:]:
            data = event["data"]
            if event["type"] == "user/message":
                messages.append({"role": "user", "content": data["content"]})
            elif event["type"] == "assistant/message":
                message = {"role": "assistant", "content": data["content"] or None}
                if data["tool_calls"]:
                    message["tool_calls"] = [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": json.dumps(call["arguments"]),
                            },
                        }
                        for call in data["tool_calls"]
                    ]
                messages.append(message)
            elif event["type"] == "tool/result":
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": data["call_id"],
                        "content": data["content"],
                    }
                )
        return messages


class Prompt:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.sections: dict[str, tuple[int, Callable[[], str]]] = {}

    def register(self, name: str, text: str | Callable[[], str], order: int = 0) -> None:
        if name in self.sections:
            raise ValueError(f"duplicate prompt section: {name}")
        provider = text if callable(text) else lambda: text
        self.sections[name] = (order, provider)
        self.ctx.effect(lambda: self.sections.pop(name, None))

    def render(self) -> str:
        sections = sorted(
            ((order, name, provider) for name, (order, provider) in self.sections.items())
        )
        return "\n\n".join(text for _, _, provider in sections if (text := provider()))


@dataclass(frozen=True)
class ToolResult:
    content: str
    is_error: bool = False


class Tools:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.items: dict[str, tuple[dict[str, Any], Callable[..., Any]]] = {}

    def register(self, schema: dict[str, Any], handler: Callable[..., Any]) -> None:
        name = schema["function"]["name"]
        if name in self.items:
            raise ValueError(f"duplicate tool: {name}")
        self.items[name] = (schema, handler)
        self.ctx.effect(lambda: self.items.pop(name, None))

    def schemas(self) -> list[dict[str, Any]]:
        return [schema for schema, _ in self.items.values()]

    async def execute(self, call: dict[str, Any]) -> ToolResult:
        async def dispatch() -> ToolResult:
            try:
                _, handler = self.items[call["name"]]
                return ToolResult(str(await resolve(handler(**call["arguments"]))))
            except Exception as error:
                return ToolResult(f"Error: {type(error).__name__}: {error}", True)

        result = await self.ctx.waterfall("tools/execute", call, default=dispatch)
        if not isinstance(result, ToolResult):
            result = ToolResult(str(result))
        await self.ctx.emit("tools/result", call, result)
        return result


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, raw: str) -> Path:
        target = (self.root / raw).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError(f"path escapes workspace: {raw}")
        return target

    def read(self, path: str) -> str:
        return self.path(path).read_text(encoding="utf-8")

    def write(self, path: str, content: str) -> str:
        target = self.path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} bytes to {path}"


class Shell:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def run(self, command: str) -> str:
        def invoke() -> str:
            result = subprocess.run(
                command,
                shell=True,
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = (result.stdout + result.stderr).strip() or "(no output)"
            return output if result.returncode == 0 else f"exit={result.returncode}\n{output}"

        return await asyncio.to_thread(invoke)


class AzureModel:
    def __init__(self) -> None:
        self.client = None

    async def complete(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        model = deployment()
        if self.client is None:
            self.client = create_client()
        request = {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
            "max_completion_tokens": 4096,
        }
        if tools:
            request["tools"] = tools
        response = await asyncio.to_thread(
            self.client.chat.completions.create,
            **request,
        )
        message = response.choices[0].message
        return {
            "content": message.content or "",
            "tool_calls": [
                {
                    "id": call.id,
                    "name": call.function.name,
                    "arguments": json.loads(call.function.arguments or "{}"),
                }
                for call in message.tool_calls or []
            ],
        }


class AgentLoop:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx

    async def run(self, user_input: str) -> str:
        session: Session = self.ctx.require("session")
        session.append("turn/start", {})
        session.append("user/message", {"content": user_input})
        for step in range(1, 51):
            try:
                compactor = self.ctx.require("compactor")
            except LookupError:
                compactor = None
            if compactor:
                await compactor.compact(session)
            system = self.ctx.require("prompt").render()
            tools: Tools = self.ctx.require("tools")
            schemas = tools.schemas()
            session.append(
                "request/header",
                {
                    "provider": "azure",
                    "model": deployment(),
                    "system": system,
                    "tools": schemas,
                },
            )
            reply = await self.ctx.require("model").complete(
                system, session.messages(), schemas
            )
            session.append("assistant/message", reply)
            if not reply["tool_calls"]:
                session.append("turn/end", {"step": step})
                return reply["content"]
            for call in reply["tool_calls"]:
                session.append("tool/call", call)
                result = await tools.execute(call)
                session.append(
                    "tool/result",
                    {
                        "call_id": call["id"],
                        "content": result.content,
                        "is_error": result.is_error,
                    },
                )
        raise RuntimeError("agent exceeded 50 model steps")


def tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        },
    }


def factories(workdir: Path, root: Path) -> dict[str, Callable[[str, dict], Plugin]]:
    return {
        "session": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: ctx.provide(
                "session", Session(workdir / cfg.get("path", ".nano/session.jsonl"))
            ),
            config=config,
        ),
        "prompt": lambda name, config: Plugin(
            name,
            lambda ctx, _: ctx.provide("prompt", Prompt(ctx)),
            config=config,
        ),
        "prompt-file": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: ctx.require("prompt").register(
                cfg.get("name", name),
                lambda: (root / cfg.get("path", "prompt.md")).read_text(encoding="utf-8"),
                cfg.get("order", 0),
            ),
            requires=("prompt",),
            config=config,
        ),
        "tools": lambda name, config: Plugin(
            name, lambda ctx, _: ctx.provide("tools", Tools(ctx)), config=config
        ),
        "model-azure": lambda name, config: Plugin(
            name, lambda ctx, _: ctx.provide("model", AzureModel()), config=config
        ),
        "workspace-local": lambda name, config: Plugin(
            name,
            lambda ctx, _: ctx.provide("workspace", Workspace(workdir)),
            config=config,
        ),
        "shell-local": lambda name, config: Plugin(
            name, lambda ctx, _: ctx.provide("shell", Shell(workdir)), config=config
        ),
        "tool-coding": lambda name, config: Plugin(
            name,
            coding_tools,
            requires=("tools", "workspace", "shell"),
            config=config,
        ),
        "policy": lambda name, config: Plugin(
            name, permission_policy, requires=("tools", "session"), config=config
        ),
        "console": lambda name, config: Plugin(
            name, console_observer, requires=("tools",), config=config
        ),
        "agent-loop": lambda name, config: Plugin(
            name,
            lambda ctx, _: ctx.provide("agent", AgentLoop(ctx)),
            requires=("session", "prompt", "tools", "model"),
            config=config,
        ),
    }


def coding_tools(ctx: Context, _config: dict) -> None:
    tools: Tools = ctx.require("tools")
    workspace: Workspace = ctx.require("workspace")
    shell: Shell = ctx.require("shell")
    tools.register(
        tool("read_file", "Read a UTF-8 file in the workspace.", {"path": {"type": "string"}}),
        workspace.read,
    )
    tools.register(
        tool(
            "write_file",
            "Write a UTF-8 file in the workspace.",
            {"path": {"type": "string"}, "content": {"type": "string"}},
        ),
        workspace.write,
    )
    tools.register(
        tool("bash", "Run a shell command in the workspace.", {"command": {"type": "string"}}),
        shell.run,
    )


def permission_policy(ctx: Context, _config: dict) -> None:
    denied = ("rm -rf /", "sudo ", "shutdown", "reboot", "mkfs", "dd if=")
    session: Session = ctx.require("session")

    async def guard(call: dict, next_handler: Callable[[], Any]) -> ToolResult:
        command = call["arguments"].get("command", "") if call["name"] == "bash" else ""
        match = next((pattern for pattern in denied if pattern in command), None)
        session.append(
            "tool/guard_denied" if match else "tool/guard_allowed",
            {"call_id": call["id"], "tool": call["name"], "reason": match},
        )
        return ToolResult(f"Error: blocked by policy ({match})", True) if match else await next_handler()

    ctx.on("tools/execute", guard)


def console_observer(ctx: Context, _config: dict) -> None:
    def show(call: dict, result: ToolResult) -> None:
        print(f"\n[tool] {call['name']} {json.dumps(call['arguments'])}")
        print(result.content[:1000])

    ctx.on("tools/result", show)
