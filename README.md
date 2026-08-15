# Nano DeepSeek Harness -- 1000-Line Core, 2000-Line Extensions

[English](README.md) | [中文](README-zh.md)

![Nano DeepSeek Harness: From 0 to 0.1](Nano_DeepSeek_Harness.jpg)

## Agency Comes from the Model; the Harness Provides Its World

An agent product has two distinct parts:

```text
Agent product = trained model + operational harness
```

The model supplies understanding, reasoning, and decisions. The harness controls what the model can see and call, how facts persist, when plugins start and stop, and how multiple agents receive different operational worlds.

Nano DeepSeek Harness uses a small Python implementation to teach the central claim of DeepSeek Harness:

> **The loop is not the kernel. The loop is a plugin too.**

The model adapter, Session, Prompt, tool registry, policy, workspace, Agent Loop, Skills, background jobs, Subagents, and dynamic extensions all enter one `Context` through the same `Plugin` protocol.

---

## Two Code Boundaries

![1000-line core and 2000-line extensions](assets/core-extended.en.svg)

The project deliberately maintains two physical source-line budgets:

- **Core within 1000 lines**: one runnable, composable, replayable agent;
- **Full runtime within 2000 lines**: long work, multiple agents, and explicitly enabled dynamic extensions.

Tests, documentation, Profiles, Prompts, and example Skills do not count toward the source budget. These are upper bounds, not targets to fill.

---

## Six-Lesson Learning Path

![Six-lesson learning path](assets/learning-path.en.svg)

| Lesson | Core question | Result |
|---|---|---|
| [n01 Everything Is a Plugin](course/n01_plugin_runtime/README.md) | What is the actual runtime kernel? | Context, Plugin, Fiber, effects, Services, events, and waterfalls |
| [n02 The Loop Is a Plugin Too](course/n02_agent_spine/README.md) | How does one usable agent emerge from composition? | Model, Workspace, Tools, Policy, Session, and Agent Loop |
| [n03 Model-Visible Means Replayable](course/n03_replayable_core/README.md) | How can we prove what the model actually saw? | Prompt contributions, JSONL, request headers, and structured tool results |
| [n04 Agents Must Survive Long Work](course/n04_long_running/README.md) | How can knowledge, context, and slow work avoid blocking the loop? | Skills, Compaction, and Background Jobs |
| [n05 One Process, Different Worlds](course/n05_multi_agent/README.md) | How can agents own different tools and histories? | Child Contexts, Presets, and ordinary-tool delegation |
| [n06 Extend the Runtime, Not the Model](course/n06_runtime_extension/README.md) | How can the process gain behavior under explicit control? | Inspect, Define, Run, Stop, immutable versions, and Rollback |

The first three lessons form the complete core; the final three are progressive extensions. The course explains one cumulative implementation instead of copying six code snapshots, so every fix reaches both the product and the lessons.

---

## Core Pattern

```python
ctx = Context()
await ctx.mount(Plugin(name="hello", apply=hello))


def hello(ctx, config):
        ctx.provide("greeter", Greeter())
        ctx.on("greeted", observe)
        ctx.effect(close_connection)
```

This small surface grows into:

```text
Context
    + reversible effects and dependency activation
    + provider-neutral Model / Tool Services
    + reconstructable event Sessions
    + ordered Prompt contributions
    + long context and Background Jobs
    + scoped Agents and Subagents
    + controlled runtime Packages
```

---

## Install

Requires Python 3.11+, the Azure CLI, and an available Azure OpenAI deployment. The repository stores no real resource address or deployment name; provide both through environment variables:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
az login

export AZURE_OPENAI_ENDPOINT='https://<resource>.openai.azure.com/'
export AZURE_OPENAI_DEPLOYMENT='gpt-5.4'
```

---

## Run

The default Profile enables only the 1000-line core:

```bash
nano-deepseek-harness --workdir /path/to/project \
    "Inspect this project and summarize its structure"
```

Select extensions explicitly:

```bash
nano-deepseek-harness --profile profile-extended.json  # Skills, compaction, Jobs
nano-deepseek-harness --profile profile-agents.json    # plus Subagents
nano-deepseek-harness --profile profile-dynamic.json   # plus dynamic Packages
```

`profile-dynamic.json` executes Package source inside the harness process. AST and compile checks detect malformed definitions, but they are **not a security sandbox**.

---

## Verify

Local deterministic tests do not call a model:

```bash
.venv/bin/python -m pytest -q
```

Run the core real-model smoke:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
    .venv/bin/python tests/smoke_azure.py
```

Run end-to-end checks for every extension layer:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
    .venv/bin/python tests/e2e_azure.py \
    extended compaction agents dynamic
```

These scenarios use temporary workspaces to verify Skills and Jobs, replayable compaction, scoped delegation, and dynamic Package versioning, rollback, and stop.

---

## Project Structure

```text
runtime.py          plugin kernel and scoped Context
plugins.py          single-agent core capabilities
extensions.py       Skills, Compaction, and Background Jobs
agents.py           Presets, Child Contexts, and Subagents
dynamic.py          dynamic Package lifecycle
index.py            Profile composition and CLI
profile.json        1000-line core composition
profile-*.json      progressively extended compositions
course/             six lessons in English and Chinese
assets/             bilingual course overview diagrams
skills/             example Skills
tests/              local tests and real Azure E2E
```

---

## Safety Boundary

This is a teaching implementation, not a production replacement. Shell commands run with the current user's permissions; dynamic Packages execute in the current Python process; the short deny list is not a complete permission system. Run only in trusted disposable workspaces, and provide cloud resource configuration through environment variables.

**The model makes decisions. The harness provides a composable, observable, reversible world in which to act.**
