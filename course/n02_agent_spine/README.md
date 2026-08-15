# n02: The Loop Is a Plugin Too -- Assemble a Usable Agent

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · [n01](../n01_plugin_runtime/README.md) <- n02 -> [n03](../n03_replayable_core/README.md)

> **"The model is a provider and the loop is a consumer. Neither is the kernel."**
>
> **Harness layer**: agent spine and profile composition.

---

## Goal

Mount a real coding agent on the plugin runtime from n01:

- an Azure model adapter;
- workspace and shell providers;
- a tool registry and coding tools;
- a permission waterfall;
- session, prompt, and agent-loop services;
- `profile.json` as the product definition.

![One model-tool loop](images/agent-loop.en.svg)

---

## The Problem

A minimal loop often constructs everything itself:

```python
model = AzureModel()
tools = {"read_file": ..., "bash": ...}
session = []
```

It runs, but it cannot be locally replaced. Testing another model, removing shell access, or inserting policy all require editing the loop.

Nano's loop only consumes stable services:

```python
session = ctx.require("session")
model = ctx.require("model")
tools = ctx.require("tools")
prompt = ctx.require("prompt")
```

The profile decides which plugins provide them.

---

## 1. The Model Adapter Is Only a Provider

`AzureModel` in [`plugins.py`](../../plugins.py) maps Azure Chat Completions into a provider-neutral value:

```python
{
    "content": "...",
    "tool_calls": [
        {"id": "...", "name": "read_file", "arguments": {...}}
    ],
}
```

The loop never reads Azure SDK response objects and never manages Azure CLI tokens. Authentication lives in [`azure_api.py`](../../azure_api.py); endpoint and deployment are supplied only through environment variables.

Another provider only needs the same `complete(system, messages, tools)` behavior.

---

## 2. The Tool Registry Separates Schema and Execution

`Tools.register()` accepts both:

- the JSON schema visible to the model;
- the Python handler visible only to the host.

The coding-tools plugin mounts:

```text
read_file    read a UTF-8 workspace file
write_file   write a UTF-8 workspace file
bash         run a command in the workspace
```

Adding a tool means mounting another plugin, not changing the loop.

`Workspace.path()` resolves and checks paths remain under the configured root. `Shell` runs in that same root. These are teaching providers, not a production sandbox.

---

## 3. Policy Wraps Tools Without Polluting Them

`permission_policy` listens on the `tools/execute` waterfall:

```text
Tool Call
   -> Policy Guard
      -> allowed: next()
      -> denied: ToolResult(is_error=True)
```

`read_file` and `bash` contain no policy branches. Tools implement capabilities; composition decides which guards wrap execution.

---

## 4. The Loop Only Drives Protocols

`AgentLoop.run()` has a small control path:

1. append the user message;
2. render prompt and tool schemas;
3. call the model service;
4. execute returned tool calls;
5. project the new messages into the next request;
6. end when the model returns no tool calls.

The loop owns no model client, tool table, or session storage. It is therefore replaceable like every other plugin.

---

## 5. The Profile Defines the Product

[`profile.json`](../../profile.json) deliberately lists consumers before providers:

```json
{"id": "agent-loop", "plugin": "agent-loop"}
```

The loop enters first but remains pending until `session`, `prompt`, `tools`, and `model` exist. A profile is declarative composition, not an ordered startup script.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`azure_api.py`](../../azure_api.py) | Azure CLI token provider and client creation |
| [`plugins.py`](../../plugins.py) `AzureModel` | Provider adaptation |
| [`plugins.py`](../../plugins.py) `Workspace/Shell` | Local action providers |
| [`plugins.py`](../../plugins.py) `Tools` | Schemas, handlers, and waterfall execution |
| [`plugins.py`](../../plugins.py) `permission_policy` | Pre-execution guard |
| [`plugins.py`](../../plugins.py) `AgentLoop` | Provider-neutral model/tool loop |
| [`index.py`](../../index.py) | Profile loading and mounting |

---

## Run

Configure a real deployment:

```bash
az login
export AZURE_OPENAI_ENDPOINT='https://<resource>.openai.azure.com/'
export AZURE_OPENAI_DEPLOYMENT='gpt-5.4'
```

Run the agent:

```bash
nano-deepseek-harness --workdir /path/to/project \
  "Create hello.txt, read it back, and verify its content"
```

Run the real end-to-end smoke:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/smoke_azure.py
```

The smoke requires the model to call `write_file` and `read_file`, then verifies exact file bytes and the session event path.

---

## Experiments

1. Remove `shell-local` and observe coding tools wait for a missing dependency.
2. Keep the registry but remove `tool-coding` and inspect the empty tool set.
3. Add a fixed-string tool plugin without editing the loop.
4. Request a command matched by the deny list and observe the guard short-circuit.
5. Replace `model-azure` while keeping the loop and tools unchanged.

---

## Acceptance Criteria

After this lesson, you should be able to answer:

- why a model is a provider, not the agent itself;
- why tool schema, execution, and policy are separate responsibilities;
- why the loop should not construct its dependencies;
- how profile order differs from dependency activation;
- how a tool result reaches the next model request.

The next lesson makes every model-visible input reconstructable after restart.
