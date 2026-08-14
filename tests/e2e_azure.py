"""Real-model end-to-end checks for every nano capability layer."""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from azure_api import deployment
from index import ROOT, compose


def calls(ctx) -> list[str]:
    return [
        event["data"]["name"]
        for event in ctx.require("session").events
        if event["type"] == "tool/call"
    ]


async def extended() -> None:
    with tempfile.TemporaryDirectory(prefix="nano-e2e-extended-") as directory:
        ctx = await compose(ROOT / "profile-extended.json", Path(directory))
        try:
            final = await ctx.require("agent").run(
                "Call load_skill with name verification. Then call job_start with the "
                "command printf NANO_E2E_JOB_54. Use job_output to read the completed "
                "output. Finish with NANO_E2E_EXTENDED_54."
            )
            used = calls(ctx)
            assert "load_skill" in used
            assert "job_start" in used
            assert "job_output" in used
            assert "NANO_E2E_EXTENDED_54" in final
            assert any("NANO_E2E_JOB_54" in job.output.read_text() for job in ctx.require("jobs").items.values())
            print("extended: ok", used)
        finally:
            await ctx.close()


async def compaction() -> None:
    with tempfile.TemporaryDirectory(prefix="nano-e2e-compaction-") as directory:
        workspace = Path(directory)
        profile = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
        profile = [
            entry
            for entry in profile
            if entry["plugin"] not in {"tool-coding", "policy", "console"}
        ]
        profile.insert(1, {"id": "compaction", "plugin": "compaction", "config": {"limit": 700}})
        profile_path = workspace / "profile.json"
        profile_path.write_text(json.dumps(profile), encoding="utf-8")
        ctx = await compose(profile_path, workspace)
        try:
            filler = "Context pressure sentence. " * 80
            session = ctx.require("session")
            session.append("turn/start", {})
            session.append("user/message", {"content": filler})
            session.append(
                "assistant/message",
                {"content": "Old context acknowledged.", "tool_calls": []},
            )
            session.append("turn/end", {"step": 1})
            final = await ctx.require("agent").run(
                "Reply with exactly NANO_E2E_COMPACT_54 and use no tools."
            )
            events = session.events
            summaries = [event for event in events if event["type"] == "history/summary"]
            assert len(summaries) == 1
            assert "NANO_E2E_COMPACT_54" in final
            restored = type(session)(workspace / ".nano" / "session.jsonl")
            assert restored.messages() == session.messages()
            print("compaction: ok", len(summaries), "summary event(s)")
        finally:
            await ctx.close()


async def agents() -> None:
    with tempfile.TemporaryDirectory(prefix="nano-e2e-agents-") as directory:
        workspace = Path(directory)
        (workspace / "evidence.txt").write_text("NANO_E2E_SUBAGENT_54", encoding="utf-8")
        ctx = await compose(ROOT / "profile-agents.json", workspace)
        try:
            final = await ctx.require("agent").run(
                "You must call delegate with preset researcher. Ask it to read evidence.txt "
                "and report the exact marker. Return that marker in your final answer."
            )
            assert "delegate" in calls(ctx)
            assert "NANO_E2E_SUBAGENT_54" in final
            child = ctx.require("subagents").children["researcher"]
            assert "read_file" in calls(child)
            assert child.require("session") is not ctx.require("session")
            print("agents: ok", calls(ctx), calls(child))
        finally:
            await ctx.close()


async def dynamic() -> None:
    source_v1 = '''def apply(ctx, config):
    ctx.require("tools").register(tool("dynamic_marker", "Return marker v1.", {}), lambda: "NANO_DYNAMIC_V1_54")
'''
    source_v2 = source_v1.replace("v1", "v2").replace("V1", "V2")
    with tempfile.TemporaryDirectory(prefix="nano-e2e-dynamic-") as directory:
        ctx = await compose(ROOT / "profile-dynamic.json", Path(directory))
        try:
            task = f"""Perform this exact tool sequence:
1. package_define name demo with this source: {source_v1!r}
2. package_run demo, then call dynamic_marker.
3. package_define demo with this source: {source_v2!r}
4. package_run demo, then call dynamic_marker.
5. package_rollback demo, then call dynamic_marker.
6. package_stop demo. Finish with NANO_E2E_DYNAMIC_54."""
            final = await ctx.require("agent").run(task)
            used = calls(ctx)
            package = ctx.require("dynamic").packages["demo"]
            assert used.count("package_define") == 2
            assert used.count("package_run") == 2
            assert used.count("dynamic_marker") == 3
            assert "package_rollback" in used and "package_stop" in used
            assert len(package.versions) == 2 and package.running is None
            assert "dynamic_marker" not in ctx.require("tools").items
            assert "NANO_E2E_DYNAMIC_54" in final
            print("dynamic: ok", used)
        finally:
            await ctx.close()


SCENARIOS = {
    "extended": extended,
    "compaction": compaction,
    "agents": agents,
    "dynamic": dynamic,
}


async def main(selected: list[str]) -> None:
    print("deployment:", deployment())
    for name in selected:
        await SCENARIOS[name]()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", nargs="*", choices=SCENARIOS, default=list(SCENARIOS))
    asyncio.run(main(parser.parse_args().scenarios))