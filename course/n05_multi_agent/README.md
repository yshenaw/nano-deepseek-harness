# n05: One Process, Different Worlds -- Scoped Contexts and Subagents

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · [n04](../n04_long_running/README.md) <- n05 -> [n06](../n06_runtime_extension/README.md)

> **"A subagent is a capability, not a recursive special case in the parent loop."**
>
> **Harness layer**: scoped composition, presets, and delegation.

---

## Goal

Host agents with different worlds in one process:

- a Researcher can only read files;
- a Worker can read, write, and run shell commands;
- both inherit one model provider and workspace;
- each owns a separate prompt, tool registry, session, and loop;
- the parent delegates through an ordinary `delegate` tool.

![Scoped agent delegation](images/scoped-agents.en.svg)

[`profile-agents.json`](../../profile-agents.json) enables this layer explicitly.

---

## The Problem

A direct implementation might add recursion to the main loop:

```python
if tool_name == "delegate":
    run_agent_loop_again(...)
```

Now the parent loop knows how to create subagents, choose presets, store their history, and transport requests. Moving the child to another process or provider requires editing the loop.

Nano models delegation as a normal capability:

```text
Parent Model
  -> delegate(preset, task)
     -> Subagents Provider
        -> Child Context
           -> Child AgentLoop
```

The parent sees only a tool call and its result.

---

## 1. Child Context: Inherit and Override

`parent.child()` creates an independent context. `require(name)` resolves in this order:

```text
child-local service
    -> parent service
       -> parent's parent ...
```

A child can inherit shared or expensive providers:

```text
model
workspace
shell
```

while locally overriding its agent world:

```text
session
prompt
tools
agent loop
```

Closing the child removes local registrations without affecting parent services.

---

## 2. Presets Compose Before Action

[`agents.py`](../../agents.py) defines two small presets:

| Preset | Prompt | Tools |
|---|---|---|
| `researcher` | investigate and return evidence; do not edit | `read_file` |
| `worker` | complete and verify delegated coding work | `read_file`, `write_file`, `bash` |

A preset is not a mode flag checked during inference. It mounts the child plugin tree before the first model request, so the model never sees capabilities outside its world.

---

## 3. Sessions Must Be Isolated

Each preset has a separate JSONL path:

```text
.nano/subagents/researcher.jsonl
.nano/subagents/worker.jsonl
```

Sharing the parent session would mix child tool calls into parent conversation, erase scope boundaries during recovery, and make it impossible to reconstruct which tool set an agent owned.

Sharing a model provider does not mean sharing a conversation world.

---

## 4. Event and Policy Inheritance

A child waterfall runs local listeners first, then inherited parent listeners. In Nano, parent policy can therefore remain a central guard and observer.

The worker does not mount a duplicate copy of the same policy, avoiding double audit for one tool call. A production system that needs truly different policy boundaries should use a scoped policy registry rather than treating this teaching inheritance model as isolation.

---

## 5. Subagent Lifecycle

`Subagents` retains constructed preset contexts so a Researcher can continue its own history. When the parent closes:

1. close all children in reverse order;
2. dispose child tools, prompts, sessions, and loops;
3. clear the child table;
4. continue unloading shared parent providers.

The same rule still holds: dependents close before providers.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`runtime.py`](../../runtime.py) `Context.child/require` | Service inheritance and override |
| [`runtime.py`](../../runtime.py) `_listeners` | Scoped listener chain |
| [`agents.py`](../../agents.py) `PRESETS` | Agent-world definitions |
| [`agents.py`](../../agents.py) `Subagents.context` | Child plugin composition |
| [`agents.py`](../../agents.py) `Subagents.run` | Provider-neutral delegation |
| [`agents.py`](../../agents.py) `mount_subagents` | Ordinary `delegate` tool registration |

---

## Run

Inspect the multi-agent profile:

```bash
.venv/bin/python index.py \
  --profile profile-agents.json \
  --dump-plugins
```

Run the real GPT-5.4 E2E:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py agents
```

The scenario verifies:

```text
Parent: delegate(researcher, task)
Child:  read_file(evidence.txt)
Parent: return the discovered marker
```

It also asserts that parent and child sessions are distinct objects.

---

## Experiments

1. Ask the Researcher to write a file and inspect its missing schema.
2. Delegate twice and observe the Researcher's continuing session.
3. Create both presets and compare prompts and tool registries.
4. Provide a same-name child service and verify the parent is unchanged.
5. Close the child and observe service resolution fall back to the parent.
6. Replace the local delegation provider with a remote implementation.

---

## Acceptance Criteria

After this lesson, you should be able to explain:

- how a child context combines inheritance and isolation;
- why a preset composes before action instead of toggling a mode;
- why subagent sessions are separate;
- why delegation should look like a normal tool;
- why children close before shared providers.
