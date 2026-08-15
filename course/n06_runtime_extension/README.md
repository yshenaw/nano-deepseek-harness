# n06: Extend the Runtime, Not the Model -- Dynamic Package Lifecycle

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · [n05](../n05_multi_agent/README.md) <- n06

> **"A model may author an in-process plugin. That is not training, evolution, or a security sandbox."**
>
> **Harness layer**: inspection, immutable definitions, activation, stop, versions, and rollback.

---

## Goal

Let the model define process-local packages through tools:

- `runtime_inspect`: observe the current composition first;
- `package_define`: validate and append an immutable version without execution;
- `package_run`: mount the selected version as a fiber;
- `package_stop`: unload runtime resources while retaining definitions;
- `package_rollback`: run the previous immutable version.

![Dynamic package lifecycle](images/dynamic-lifecycle.en.svg)

Only [`profile-dynamic.json`](../../profile-dynamic.json) exposes these tools. Core and ordinary extension profiles never execute model-authored source.

---

## Establish the Boundary First

A dynamic package may change behavior in the current harness process:

```text
add a tool
add a listener
add a service
mount or unmount a fiber
```

It cannot:

- update model weights;
- compute gradients or train a checkpoint;
- promote experimental code into reviewed source automatically;
- turn an in-process Python VM into a security sandbox.

The accurate term is **controlled runtime extension**, not model self-evolution.

---

## 1. Inspect Before Authoring

`runtime_inspect` returns:

```text
visible Services
current Tools
mounted Fibers and states
dynamic Packages, version counts, current, and running
```

Dynamic code should not guess its host API. Inspection reduces duplicate tool names, missing service assumptions, and stale beliefs about current package state.

---

## 2. Define and Run Are Separate Decisions

`package_define(name, source)` only:

1. validates the package name;
2. parses Python with `ast.parse`;
3. requires a top-level `apply(ctx, config)`;
4. compiles without executing;
5. computes a source digest;
6. appends an immutable `Version`.

Its result explicitly says `not running`.

Describing a capability is not host approval to execute it. A production host can place review, signatures, or an external sandbox between Define and Run.

---

## 3. Run Creates an Ordinary Fiber

Only Run executes compiled source, obtains `apply`, and constructs:

```python
Plugin(
    name="dynamic:<package>@<version>",
    apply=namespace["apply"],
    requires=("tools",),
)
```

Activation still goes through `Context.mount()`. Dynamic tools use the same registry and effect ownership, so stopping the fiber removes them automatically.

There is no second lifecycle for dynamic behavior.

---

## 4. Stop Behavior Without Deleting Definition

`package_stop` calls `Context.unmount(fiber)`:

```text
ACTIVE fiber
  -> reverse owned effects
  -> remove dynamic tools/listeners/services
  -> DISPOSED
```

The package's version history and current pointer remain. Stop is a runtime resource operation, not history deletion.

---

## 5. Append Versions and Roll Back

Every Define appends:

```text
demo@1
demo@2
demo@3
```

Old source is never overwritten. Run selects the latest version by default; Rollback activates `current - 1`.

The minimal upgrade transaction is:

1. remember the old running version;
2. stop its fiber;
3. try to mount the target version;
4. restore the old version if activation fails;
5. re-raise the original failure.

A failed upgrade does not permanently remove a working capability.

---

## 6. Why This Is Not a Security Boundary

AST and `compile()` detect syntax and entry-point errors. `exec()` still runs in the harness Python process with objects exposed to it and the current user's permissions.

This teaching implementation has no OS isolation, filesystem capability sandbox, CPU or memory quota, source signature, approval system, or process fault boundary.

Enable the dynamic profile only in trusted disposable environments.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`dynamic.py`](../../dynamic.py) `Version/Package` | Immutable source versions and pointers |
| [`dynamic.py`](../../dynamic.py) `inspect` | Runtime visibility |
| [`dynamic.py`](../../dynamic.py) `define` | Validation, digest, and append |
| [`dynamic.py`](../../dynamic.py) `run` | Execution and fiber mounting |
| [`dynamic.py`](../../dynamic.py) `stop/rollback` | Resource stop and version switching |
| [`runtime.py`](../../runtime.py) `unmount` | Dependency guard and effect disposal |

---

## Run

Inspect composition without executing a package:

```bash
.venv/bin/python index.py \
  --profile profile-dynamic.json \
  --dump-plugins
```

Run the real GPT-5.4 E2E:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py dynamic
```

The scenario requires this complete sequence:

```text
define v1 -> run -> call dynamic tool
define v2 -> run -> call dynamic tool
rollback  -> call v1 behavior
stop      -> dynamic tool disappears
```

---

## Experiments

1. Define invalid syntax and verify no package runs.
2. Define valid source and verify its tool is still absent.
3. Run, call the dynamic tool, then stop and verify effect cleanup.
4. Throw during a new version's `apply` and verify old-version recovery.
5. Try to unmount a provider with active dependents.
6. Add explicit human approval between Define and Run.

---

## Acceptance Criteria

After this lesson, you should clearly distinguish:

- definition from execution;
- current version from running version;
- stopping resources from deleting history;
- append-only versions from source overwrite;
- runtime extension from model training;
- input validation from an actual security sandbox.

Nano DeepSeek Harness has now followed one plugin model from its smallest context to controlled runtime extension.
