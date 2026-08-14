import asyncio
from pathlib import Path

from agents import Subagents
from dynamic import DynamicPackages
from extensions import Compactor, Jobs, Skills
from plugins import Prompt, Session, Shell, ToolResult, Tools, Workspace, permission_policy, tool
from runtime import Context, Plugin, State

ROOT = Path(__file__).resolve().parents[1]


def test_dependencies_activate_out_of_order_and_effects_reverse():
    events = []

    def consumer(ctx, _config):
        events.append(f"start:{ctx.require('clock')}")
        ctx.effect(lambda: events.append("stop:consumer"))

    async def scenario():
        ctx = Context()
        dependent = await ctx.mount(Plugin("consumer", consumer, ("clock",)))
        assert dependent.state is State.PENDING

        def provider(context, _config):
            context.provide("clock", "utc")
            context.effect(lambda: events.append("stop:provider"))

        await ctx.mount(Plugin("provider", provider))
        assert dependent.state is State.ACTIVE
        await ctx.close()

    asyncio.run(scenario())
    assert events == ["start:utc", "stop:consumer", "stop:provider"]


def test_prompt_contributions_are_ordered_and_reversible():
    async def scenario():
        ctx = Context()
        await ctx.mount(
            Plugin(
                "later",
                lambda context, _: context.require("prompt").register("later", "second", 20),
                ("prompt",),
            )
        )
        await ctx.mount(
            Plugin(
                "prompt",
                lambda context, _: context.provide("prompt", Prompt(context)),
            )
        )
        await ctx.mount(
            Plugin(
                "earlier",
                lambda context, _: context.require("prompt").register("earlier", "first", 10),
                ("prompt",),
            )
        )
        prompt = ctx.require("prompt")
        assert prompt.render() == "first\n\nsecond"
        await ctx.close()
        assert prompt.sections == {}

    asyncio.run(scenario())


def test_session_jsonl_cold_restore_rebuilds_messages(tmp_path):
    path = tmp_path / "session.jsonl"
    session = Session(path)
    session.append("user/message", {"content": "hello"})
    session.append("assistant/message", {"content": "hi", "tool_calls": []})

    restored = Session(path)
    assert restored.events == session.events
    assert restored.messages() == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
    ]


def test_tool_pipeline_records_guard_and_structured_errors(tmp_path):
    async def scenario():
        ctx = Context()
        await ctx.mount(
            Plugin(
                "policy",
                permission_policy,
                ("tools", "session"),
            )
        )
        await ctx.mount(
            Plugin(
                "session",
                lambda context, _: context.provide(
                    "session", Session(tmp_path / "session.jsonl")
                ),
            )
        )
        await ctx.mount(
            Plugin(
                "tools",
                lambda context, _: context.provide("tools", Tools(context)),
            )
        )

        def register(context, _config):
            context.require("tools").register(tool("explode", "Fail.", {}), lambda: 1 / 0)

        await ctx.mount(Plugin("explode", register, ("tools",)))
        tools = ctx.require("tools")
        failed = await tools.execute({"id": "1", "name": "explode", "arguments": {}})
        denied = await tools.execute(
            {"id": "2", "name": "bash", "arguments": {"command": "sudo reboot"}}
        )

        assert failed == ToolResult("Error: ZeroDivisionError: division by zero", True)
        assert denied.is_error and "blocked by policy" in denied.content
        kinds = [event["type"] for event in ctx.require("session").events]
        assert kinds == ["tool/guard_allowed", "tool/guard_denied"]
        await ctx.close()

    asyncio.run(scenario())


def test_summary_replaces_visible_history_without_deleting_events(tmp_path):
    path = tmp_path / "session.jsonl"
    session = Session(path)
    session.append("user/message", {"content": "old question"})
    session.append("assistant/message", {"content": "old answer", "tool_calls": []})
    session.append("history/summary", {"content": "old exchange", "through_seq": 1})
    session.append("user/message", {"content": "new question"})

    assert len(session.events) == 4
    assert Session(path).messages() == [
        {
            "role": "user",
            "content": "<conversation_summary>\nold exchange\n</conversation_summary>",
        },
        {"role": "user", "content": "new question"},
    ]


def test_compaction_preserves_the_current_turn(tmp_path):
    class Model:
        async def complete(self, system, messages, tools):
            assert messages == [
                {"role": "user", "content": "old question " * 20},
                {"role": "assistant", "content": "old answer"},
            ]
            return {"content": "old exchange", "tool_calls": []}

    async def scenario():
        session = Session(tmp_path / "session.jsonl")
        session.append("turn/start", {})
        session.append("user/message", {"content": "old question " * 20})
        session.append("assistant/message", {"content": "old answer", "tool_calls": []})
        session.append("turn/end", {"step": 1})
        session.append("turn/start", {})
        session.append("user/message", {"content": "current task"})
        compactor = Compactor(Model(), limit=100)

        assert await compactor.compact(session)
        assert not await compactor.compact(session)
        assert session.messages() == [
            {
                "role": "user",
                "content": "<conversation_summary>\nold exchange\n</conversation_summary>",
            },
            {"role": "user", "content": "current task"},
        ]

    asyncio.run(scenario())


def test_skills_advertise_catalog_then_load_body(tmp_path):
    manifest = tmp_path / "review" / "SKILL.md"
    manifest.parent.mkdir()
    manifest.write_text(
        "---\nname: review\ndescription: Review a change.\n---\nCheck behavior first.\n",
        encoding="utf-8",
    )
    skills = Skills(tmp_path)

    assert skills.catalog() == [{"name": "review", "description": "Review a change."}]
    assert "Check behavior first" not in skills.prompt()
    assert skills.load("review") == "Check behavior first."


def test_background_job_is_queryable_and_closed(tmp_path):
    jobs = Jobs(tmp_path)
    job_id = jobs.start("printf ready")
    jobs.items[job_id].process.wait(timeout=5)

    assert jobs.listing() == '[{"id": "job-1", "command": "printf ready", "status": "completed"}]'
    assert jobs.read(job_id) == "status=completed\nready"
    jobs.close()
    assert jobs.items[job_id].stream.closed


def test_child_context_inherits_and_locally_overrides_parent():
    seen = []

    async def scenario():
        parent = Context()
        await parent.mount(
            Plugin("parent-value", lambda ctx, _: ctx.provide("value", "parent"))
        )
        await parent.mount(
            Plugin("parent-listener", lambda ctx, _: ctx.on("tick", lambda: seen.append("parent")))
        )
        child = parent.child()
        await child.mount(
            Plugin("child-value", lambda ctx, _: ctx.provide("value", "child"))
        )
        await child.mount(
            Plugin("child-listener", lambda ctx, _: ctx.on("tick", lambda: seen.append("child")))
        )

        assert child.require("value") == "child"
        await child.emit("tick")
        await child.close()
        assert child.require("value") == "parent"
        assert parent.require("value") == "parent"
        await parent.close()

    asyncio.run(scenario())
    assert seen == ["child", "parent"]


def test_subagent_presets_have_separate_worlds(tmp_path):
    async def scenario():
        parent = Context()
        model = object()
        await parent.mount(Plugin("model", lambda ctx, _: ctx.provide("model", model)))
        await parent.mount(
            Plugin(
                "workspace",
                lambda ctx, _: ctx.provide("workspace", Workspace(tmp_path)),
            )
        )
        await parent.mount(
            Plugin("shell", lambda ctx, _: ctx.provide("shell", Shell(tmp_path)))
        )
        subagents = Subagents(parent, tmp_path)
        researcher = await subagents.context("researcher")
        worker = await subagents.context("worker")

        assert researcher.require("model") is worker.require("model") is model
        assert researcher.require("session") is not worker.require("session")
        assert set(researcher.require("tools").items) == {"read_file"}
        assert set(worker.require("tools").items) == {"read_file", "write_file", "bash"}
        await subagents.close()
        await parent.close()

    asyncio.run(scenario())


def test_dynamic_packages_define_run_rollback_and_stop():
    source_v1 = '''
def apply(ctx, config):
    ctx.require("tools").register(
        tool("dynamic_greet", "Return the dynamic version.", {}),
        lambda: "v1",
    )
'''
    source_v2 = source_v1.replace('"v1"', '"v2"')
    broken = "def apply(ctx, config):\n    raise RuntimeError('broken upgrade')\n"

    async def scenario():
        ctx = Context()
        await ctx.mount(
            Plugin("tools", lambda context, _: context.provide("tools", Tools(context)))
        )
        packages = DynamicPackages(ctx)
        assert "not running" in packages.define("greeter", source_v1)
        assert "dynamic_greet" not in ctx.require("tools").items

        await packages.run("greeter")
        result = await ctx.require("tools").execute(
            {"id": "1", "name": "dynamic_greet", "arguments": {}}
        )
        assert result.content == "v1"

        packages.define("greeter", source_v2)
        await packages.run("greeter")
        result = await ctx.require("tools").execute(
            {"id": "2", "name": "dynamic_greet", "arguments": {}}
        )
        assert result.content == "v2"

        await packages.rollback("greeter")
        result = await ctx.require("tools").execute(
            {"id": "3", "name": "dynamic_greet", "arguments": {}}
        )
        assert result.content == "v1"

        packages.define("greeter", broken)
        try:
            await packages.run("greeter")
        except RuntimeError as error:
            assert str(error) == "broken upgrade"
        else:
            raise AssertionError("broken package unexpectedly ran")
        assert packages.packages["greeter"].running == 1
        assert "dynamic_greet" in ctx.require("tools").items

        await packages.stop("greeter")
        assert "dynamic_greet" not in ctx.require("tools").items
        assert len(packages.packages["greeter"].versions) == 3
        await ctx.close()

    asyncio.run(scenario())


def test_source_line_budgets():
    def lines(*names):
        return sum(len((ROOT / name).read_text(encoding="utf-8").splitlines()) for name in names)

    core = ("runtime.py", "plugins.py", "index.py", "azure_api.py")
    extended = (*core, "extensions.py", "agents.py", "dynamic.py")
    assert lines(*core) <= 1000
    assert lines(*extended) <= 2000
