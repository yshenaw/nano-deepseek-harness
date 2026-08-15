# n01: Everything Is a Plugin -- Build the Smallest Composition Runtime

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · n01 -> [n02](../n02_agent_spine/README.md)

> **"The loop is not the kernel. The composition protocol is."**
>
> **Harness layer**: lifecycle and composition.

---

## Goal

This lesson does not build an agent yet. It builds the smallest runtime capable of hosting every later capability:

- `Plugin` describes one contribution;
- `Fiber` represents one mounted instance;
- `Context` owns services, listeners, and fibers;
- effects make every registration reversible;
- dependencies, not profile order, decide activation;
- events broadcast facts, while waterfalls wrap decisions.

![Plugin lifecycle and dependency activation](images/plugin-lifecycle.en.svg)

---

## The Problem

A direct agent loop is easy to write:

```python
while True:
    reply = model.complete(messages, tools)
    if reply.tool_calls:
        execute(reply.tool_calls)
```

But it quietly creates a privileged center. The loop owns the model, tools, session, policy, and eventually compaction and subagents. Every new capability requires another branch or another registry.

Nano starts one level lower:

```text
Smallest acting agent:      one loop + one tool
Smallest composable runtime: one Context + one Plugin
```

There is no model yet, but there is already one answer to how every future component enters and leaves the application.

---

## 1. Plugin Describes a Contribution

[`runtime.py`](../../runtime.py) defines a plugin with four fields:

```python
@dataclass(frozen=True)
class Plugin:
    name: str
    apply: Apply
    requires: tuple[str, ...] = ()
    config: dict[str, Any] = field(default_factory=dict)
```

- `name` is its composition identity;
- `apply` contributes behavior during activation;
- `requires` names stable service dependencies;
- `config` belongs to this mounted instance.

A plugin receives a `Context` instead of importing a global application object. Tests and profiles can therefore choose different providers without editing consumers.

---

## 2. Fiber Owns Runtime State

Mounting creates a `Fiber`:

```text
PENDING -> ACTIVE -> DISPOSED
             |
             +-- owned effects
             +-- provided services
```

`PENDING` matters. A profile may list a consumer before its provider. The consumer waits until its dependencies exist instead of making configuration order change product behavior.

When a provider appears, `Context._activate_ready()` revisits pending fibers and activates every now-satisfied plugin.

---

## 3. Every Registration Must Be Reversible

Services, listeners, prompt sections, and tools eventually share one ownership rule:

```python
ctx.provide("clock", Clock())
ctx.on("tick", observe)
ctx.effect(close_connection)
```

A `ContextVar` identifies the fiber currently loading. On unload, the runtime executes that fiber's disposers in reverse order:

```text
register: connection -> service -> listener
unload:   listener -> service -> connection
```

This is not merely cleanup style. Local recomposition is impossible if registrations cannot be removed.

---

## 4. Depend on a Service, Not Its Provider

A consumer declares:

```python
Plugin("consumer", apply_consumer, requires=("clock",))
```

It does not depend on `LocalClockPlugin` or `RemoteClockPlugin`. The profile selects a provider; the consumer only calls `ctx.require("clock")`.

During shutdown, consumers unload before providers so their cleanup can still use required services.

---

## 5. Events and Waterfalls

An ordinary event broadcasts a fact that has already happened:

```python
await ctx.emit("tools/result", call, result)
```

A waterfall wraps an operation that can still be decided:

```python
await ctx.waterfall("tools/execute", call, default=execute)
```

A listener may call `next()` to delegate or return directly to short-circuit the remaining chain. Policy can therefore wrap tool execution without contaminating tool handlers.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`runtime.py`](../../runtime.py) `Plugin` | Contribution and dependency declaration |
| [`runtime.py`](../../runtime.py) `Fiber` | State, effects, and service ownership |
| [`runtime.py`](../../runtime.py) `Context.mount` | Fiber creation and activation |
| [`runtime.py`](../../runtime.py) `provide/effect/on` | Fiber-owned registrations |
| [`runtime.py`](../../runtime.py) `emit/waterfall` | Facts and middleware control flow |
| [`runtime.py`](../../runtime.py) `close/unmount` | Whole-tree and single-fiber disposal |

---

## Run

This lesson is fully local:

```bash
.venv/bin/python -m pytest -q \
  tests/test_runtime.py::test_dependencies_activate_out_of_order_and_effects_reverse
```

Inspect the default composition without calling a model:

```bash
.venv/bin/python index.py --dump-plugins
```

---

## Experiments

1. Put the provider before the consumer and verify behavior is unchanged.
2. Remove the provider and observe the consumer remain pending.
3. Register three effects and verify strict reverse disposal.
4. Add two waterfall listeners and let the first short-circuit the second.
5. Try to unmount a provider with active dependents and observe rejection.

---

## Acceptance Criteria

After this lesson, you should be able to explain:

- why Plugin and Fiber are different concepts;
- why effects belong to a specific fiber;
- why the dependency graph controls activation;
- how events differ from waterfalls;
- why the agent loop can later enter as an ordinary plugin.

The next lesson assembles a real acting agent through this one mechanism.
