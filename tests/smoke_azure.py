"""Real-model smoke test. This intentionally has no fake or replay mode."""

import asyncio
import tempfile
from pathlib import Path

from index import ROOT, compose


async def smoke() -> None:
    with tempfile.TemporaryDirectory(prefix="nano-deepseek-harness-") as directory:
        workspace = Path(directory)
        ctx = await compose(ROOT / "profile.json", workspace)
        try:
            final = await ctx.require("agent").run(
                "Create smoke.txt containing exactly NANO_E2E_CORE_54 with no extra "
                "characters or newline. Then read it back and confirm."
            )
            content = (workspace / "smoke.txt").read_text(encoding="utf-8")
            assert content == "NANO_E2E_CORE_54"
            event_types = [event["type"] for event in ctx.require("session").events]
            assert "request/header" in event_types
            assert "tool/call" in event_types
            assert "tool/guard_allowed" in event_types
            assert "tool/result" in event_types
            assert event_types[-1] == "turn/end"
            print(final)
            print(f"verified: {workspace / 'smoke.txt'} = {content!r}")
            print(f"session events: {len(event_types)}")
        finally:
            await ctx.close()


if __name__ == "__main__":
    asyncio.run(smoke())
