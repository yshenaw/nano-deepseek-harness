# n03: Model-Visible Means Replayable -- Complete the 1000-Line Core

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · [n02](../n02_agent_spine/README.md) <- n03 -> [n04](../n04_long_running/README.md)

> **"Messages are not truth. They are one projection of the event stream."**
>
> **Harness layer**: prompt assembly, event sessions, persistence, and tool audit.

---

## Goal

Turn a runnable agent into an explainable and recoverable harness:

- prompts assemble from ordered contributions;
- sessions are append-only event streams;
- every request records its exact header before the model call;
- tool results contain `content` and `is_error`;
- guard decisions become events;
- JSONL cold loading reconstructs the same messages.

![From request recording to cold recovery](images/replayable-request.en.svg)

The core remains below 1000 physical source lines, but it is already a complete product.

---

## The Problem

A mutable chat history can answer what the next request plans to send, but not all of these questions:

- What exact system prompt was rendered?
- Which tool schemas were visible?
- Did policy allow the tool call?
- Was a result denied, failed, or successful?
- Can UI, recovery, and model input derive from one source of truth?

The session therefore stores domain events instead of treating provider messages as truth.

---

## 1. Prompts Are Contributions

`Prompt.register(name, text, order)` lets plugins own sections independently:

```text
0   base instructions
50  skill catalog
... future scoped context
```

`render()` sorts by `(order, name)`. Registration is a fiber-owned effect, so unloading a plugin removes its section.

Identity, knowledge catalogs, runtime state, and policy guidance can enter and leave without editing one giant prompt string.

---

## 2. Events Are the Source of Truth

Each event contains:

```json
{
  "seq": 7,
  "time": 1780000000.0,
  "type": "tool/result",
  "data": {"call_id": "call_1", "content": "...", "is_error": false}
}
```

Core invariants:

- `seq` is contiguous from zero;
- accepted events are never reordered or mutated;
- `messages()` projects from events each time;
- JSONL stores one accepted fact per line;
- cold loading rejects sequence gaps.

---

## 3. Log the Header Before the Request

Before calling the model, the loop appends `request/header` with:

```text
provider
model
rendered system prompt
exact tool schemas
```

If the network request fails, the log still reconstructs what was about to be sent. Logging only after success would lose the failure boundary.

Stable prompt, tool schemas, and append-only messages also create stable prefixes for provider prompt caching. Nano does not implement or store the model's KV cache itself.

---

## 4. Tool Results Must Be Structured

Tool execution returns:

```python
ToolResult(content="...", is_error=False)
```

One protocol covers successful handlers, handler exceptions, and policy denials. The next model request always receives a tool message correlated by `call_id`.

The guard also appends either:

```text
tool/guard_allowed
tool/guard_denied
```

The event stream can therefore distinguish a failed tool from a tool that never received permission to execute.

---

## 5. Cold Recovery Must Produce the Same Projection

On restart, `Session(path)` reads JSONL and validates sequence continuity. The essential equality is:

```python
restored.messages() == live_session.messages()
```

If it fails, model input depends on hidden process state that was not persisted.

The default session file lives at `.nano/session.jsonl` inside the workspace. `.nano/` is ignored by Git.

---

## Event Path

A turn with a tool call looks like:

```text
turn/start
user/message
request/header
assistant/message (tool call)
tool/call
tool/guard_allowed
tool/result
request/header
assistant/message (final)
turn/end
```

UI, debugging, recovery, and future projections consume the same stream instead of maintaining separate truths.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`plugins.py`](../../plugins.py) `Session` | Append, JSONL, and message projection |
| [`plugins.py`](../../plugins.py) `Prompt` | Ordered reversible contributions |
| [`plugins.py`](../../plugins.py) `ToolResult/Tools` | Structured execution results |
| [`plugins.py`](../../plugins.py) `AgentLoop` | Request header and event ordering |
| [`plugins.py`](../../plugins.py) `permission_policy` | Guard facts |
| [`tests/test_runtime.py`](../../tests/test_runtime.py) | Recovery, prompt, guard, and LOC contracts |

---

## Run

Local validation:

```bash
.venv/bin/python -m pytest -q
```

Real GPT-5.4 validation:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/smoke_azure.py
```

Inspect composition without a model request:

```bash
.venv/bin/python index.py --dump-plugins
```

---

## Experiments

1. Append two events, reopen the session, and compare messages.
2. Delete a middle JSONL row and observe cold-load rejection.
3. Register same-order prompt sections and inspect name-based tie breaking.
4. Raise inside a tool handler and verify the loop returns an error tool message.
5. Deny a Bash call and verify `tool/guard_denied` without command output.
6. Exceed 1000 core lines and observe the source-budget test fail.

---

## Acceptance Criteria

From JSONL alone, you should be able to determine:

- what the user asked;
- which model, prompt, and tool set each request used;
- which tool call the model selected;
- whether policy allowed it;
- whether execution succeeded, failed, or was denied;
- which messages the next request sees after restart.

The 1000-line core is now complete. Every later capability is an optional plugin extension.
