# nano-deepseek-harness

[English](README.md) | [中文](README-zh.md)

A minimal reproduction of [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness): **Everything is a Plugin**.

The project has two deliberate size boundaries:

- **1000-line core**: one usable, composable, replayable coding agent;
- **2000-line extended runtime**: long work, multiple agents, and opt-in runtime extension.

Only installable Python source counts toward those limits. Tests, documentation, profiles, prompts, and example skills do not.

The model adapter, session log, prompt, tool registry, coding tools, permission policy, console observer, and agent loop all enter through the same `Plugin` protocol. `profile.json` composes the final application.

```mermaid
flowchart LR
    profile["profile.json"] --> context["Context"]
    context --> model["model plugin"]
    context --> session["JSONL session plugin"]
    context --> prompt["prompt contributions"]
    context --> tools["tools plugin"]
    context --> policy["policy plugin"]
    context --> loop["agent-loop plugin"]
    loop -->|services| model
    loop -->|services| session
    loop -->|services| tools
    policy -->|waterfall| tools
```

The profile deliberately lists consumers before providers. Fibers remain `pending` until their required services exist, proving that dependencies determine activation rather than configuration order. Registrations are reversible effects, and consumers are disposed before their providers.

## Six lessons

| Lesson | Question | Result |
|---|---|---|
| [n01 Everything Is a Plugin](course/n01_plugin_runtime/README.zh.md) | What is the actual runtime kernel? | Context, Plugin, Fiber, effects, services, events, and waterfalls |
| [n02 The Loop Is a Plugin Too](course/n02_agent_spine/README.zh.md) | How does one usable agent emerge? | Profile-composed model, workspace, tools, policy, session, and loop |
| [n03 Model-Visible Means Replayable](course/n03_replayable_core/README.zh.md) | Can the exact model input be reconstructed? | Prompt contributions, JSONL events, request headers, and structured tool results |
| [n04 Agents Must Survive Long Work](course/n04_long_running/README.zh.md) | How does work continue without filling or blocking context? | Skills, compaction, and background jobs |
| [n05 One Process, Different Worlds](course/n05_multi_agent/README.zh.md) | How can agents have different tools and histories? | Child contexts, presets, and subagents |
| [n06 Extend the Runtime, Not the Model](course/n06_runtime_extension/README.zh.md) | How can the process gain behavior without changing model weights? | Inspect, define, run, stop, immutable versions, and rollback |

n01-n03 form the core. n04-n06 are extensions; model-authored code is never enabled by the core profile.

The current installable source is 663 physical lines for the core and 1143 lines with every extension. The limits are budgets, not targets.

## Install

Requires Python 3.11+, the Azure CLI, and an authenticated Azure session:

```bash
az login
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

The repository contains no Azure resource address or deployment default. Set both values in the environment before a real model request:

```bash
export AZURE_OPENAI_ENDPOINT='https://<resource>.openai.azure.com/'
export AZURE_OPENAI_DEPLOYMENT='gpt-5.4'
```

## Run

Start the interactive agent in a project directory:

```bash
nano-deepseek-harness
```

Run one task:

```bash
nano-deepseek-harness "Inspect this project and summarize its architecture"
```

Point the agent at another workspace:

```bash
nano-deepseek-harness --workdir /path/to/project "Create hello.txt and verify it"
```

Accepted session events are appended to `<workdir>/.nano/session.jsonl`. Starting the agent again in the same workspace cold-loads that log and rebuilds the provider-neutral chat messages from it.

Inspect the resolved plugin tree without making a model request:

```bash
nano-deepseek-harness --dump-plugins
```

Select extensions explicitly:

```bash
nano-deepseek-harness --profile profile-extended.json   # skills, compaction, jobs
nano-deepseek-harness --profile profile-agents.json     # plus scoped subagents
nano-deepseek-harness --profile profile-dynamic.json    # plus dynamic packages
```

Child agents inherit the parent model, workspace, shell, and policy observation while owning separate prompts, tools, sessions, and loop services. Delegation is an ordinary `delegate` tool rather than a branch in the parent loop.

## Verify

The deterministic tests cover lifecycle ordering, prompt composition, JSONL recovery, and the structured tool pipeline without calling a model:

```bash
.venv/bin/python -m pytest -q
```

The model smoke test always calls the real Azure deployment. It uses a temporary workspace and verifies the file produced by the agent:

```bash
.venv/bin/python tests/smoke_azure.py
```

## Files

```text
index.py          profile loader and CLI
runtime.py        Context, Plugin, Fiber, services, events, effects
plugins.py        core agent capability plugins
extensions.py     skills, compaction, and background jobs
agents.py         scoped presets and subagent delegation
dynamic.py        opt-in dynamic package lifecycle
azure_api.py      Azure OpenAI provider adapter
profile.json      core application composition
profile-*.json    progressively extended compositions
prompt.md         base prompt contribution
skills/           progressively loaded example skills
tests/            deterministic core tests and real-model smoke
```

This is a teaching reproduction, not an API-compatible or production replacement for DeepSeek Harness. Shell commands run with the current user's permissions; use it only in workspaces you trust. `profile-dynamic.json` can execute package source in the harness process. Its AST and compile checks catch malformed definitions but are not a sandbox or security boundary.
