"""Optional skills, compaction, and background-job plugins."""

from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from plugins import Prompt, Session, Tools, tool
from runtime import Context, Plugin


class Skills:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    @staticmethod
    def parse(path: Path) -> tuple[dict[str, str], str]:
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            raise ValueError(f"skill lacks frontmatter: {path}")
        header, body = text[4:].split("\n---\n", 1)
        metadata = {}
        for line in header.splitlines():
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip()
        return metadata, body.strip()

    def catalog(self) -> list[dict[str, str]]:
        items = []
        for path in sorted(self.root.glob("*/SKILL.md")):
            metadata, _ = self.parse(path)
            items.append(
                {"name": metadata["name"], "description": metadata["description"]}
            )
        return items

    def load(self, name: str) -> str:
        matches = [path for path in self.root.glob("*/SKILL.md") if self.parse(path)[0]["name"] == name]
        if len(matches) != 1:
            raise KeyError(f"unknown or duplicate skill: {name}")
        return self.parse(matches[0])[1]

    def prompt(self) -> str:
        catalog = self.catalog()
        if not catalog:
            return ""
        lines = ["Load a skill with load_skill when its description matches the task:"]
        lines.extend(f"- {item['name']}: {item['description']}" for item in catalog)
        return "\n".join(lines)


class Compactor:
    SYSTEM = "Summarize the conversation for another coding agent. Preserve constraints, decisions, paths, failures, and unfinished work."

    def __init__(self, model: Any, limit: int = 24_000) -> None:
        self.model = model
        self.limit = limit

    async def compact(self, session: Session) -> bool:
        starts = [event["seq"] for event in session.events if event["type"] == "turn/start"]
        if not starts:
            return False
        through_seq = starts[-1] - 1
        if through_seq < 0:
            return False
        if any(
            event["type"] == "history/summary"
            and event["data"]["through_seq"] >= through_seq
            for event in session.events
        ):
            return False
        messages = session.messages(through_seq)
        size = len(json.dumps(messages, ensure_ascii=False).encode())
        if size <= self.limit:
            return False
        response = await self.model.complete(self.SYSTEM, messages, [])
        session.append(
            "history/summary",
            {"content": response["content"], "through_seq": through_seq},
        )
        return True


@dataclass
class Job:
    id: str
    command: str
    process: subprocess.Popen
    output: Path
    stream: Any

    @property
    def status(self) -> str:
        code = self.process.poll()
        if code is None:
            return "running"
        return "completed" if code == 0 else "failed"


class Jobs:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.directory = self.root / ".nano" / "jobs"
        self.items: dict[str, Job] = {}

    def start(self, command: str) -> str:
        job_id = f"job-{len(self.items) + 1}"
        self.directory.mkdir(parents=True, exist_ok=True)
        output = self.directory / f"{job_id}.log"
        stream = output.open("w", encoding="utf-8")
        process = subprocess.Popen(
            command,
            shell=True,
            cwd=self.root,
            stdout=stream,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        self.items[job_id] = Job(job_id, command, process, output, stream)
        return job_id

    def read(self, job_id: str) -> str:
        job = self.items[job_id]
        job.stream.flush()
        output = job.output.read_text(encoding="utf-8")
        return f"status={job.status}\n{output}".rstrip()

    def listing(self) -> str:
        return json.dumps(
            [{"id": job.id, "command": job.command, "status": job.status} for job in self.items.values()]
        )

    def stop(self, job_id: str) -> str:
        job = self.items[job_id]
        if job.process.poll() is None:
            os.killpg(job.process.pid, signal.SIGTERM)
            job.process.wait(timeout=5)
        return f"{job_id}: {job.status}"

    def close(self) -> None:
        for job in self.items.values():
            if job.process.poll() is None:
                os.killpg(job.process.pid, signal.SIGTERM)
                job.process.wait(timeout=5)
            job.stream.close()


def mount_skills(ctx: Context, config: dict[str, Any], root: Path) -> None:
    skills = Skills(root / config.get("path", "skills"))
    ctx.provide("skills", skills)
    prompt: Prompt = ctx.require("prompt")
    prompt.register("skills", skills.prompt, config.get("order", 50))
    tools: Tools = ctx.require("tools")
    tools.register(
        tool("load_skill", "Load one advertised skill.", {"name": {"type": "string"}}),
        skills.load,
    )


def mount_jobs(ctx: Context, _config: dict[str, Any], workdir: Path) -> None:
    jobs = Jobs(workdir)
    ctx.provide("jobs", jobs)
    ctx.effect(jobs.close)
    tools: Tools = ctx.require("tools")
    tools.register(
        tool("job_start", "Start a background shell command.", {"command": {"type": "string"}}),
        jobs.start,
    )
    tools.register(tool("job_list", "List background jobs.", {}), jobs.listing)
    tools.register(
        tool("job_output", "Read job status and output.", {"job_id": {"type": "string"}}),
        jobs.read,
    )
    tools.register(
        tool("job_stop", "Stop a background job.", {"job_id": {"type": "string"}}),
        jobs.stop,
    )


def factories(workdir: Path, root: Path) -> dict[str, Callable[[str, dict], Plugin]]:
    return {
        "skills": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: mount_skills(ctx, cfg, root),
            requires=("prompt", "tools"),
            config=config,
        ),
        "compaction": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: ctx.provide(
                "compactor", Compactor(ctx.require("model"), cfg.get("limit", 24_000))
            ),
            requires=("model",),
            config=config,
        ),
        "jobs": lambda name, config: Plugin(
            name,
            lambda ctx, cfg: mount_jobs(ctx, cfg, workdir),
            requires=("tools",),
            config=config,
        ),
    }