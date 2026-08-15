# n04: Agents Must Survive Long Work -- Skills, Compaction, and Jobs

[English](README.md) | [中文](README.zh.md)

[Course home](../../README.md) · [n03](../n03_replayable_core/README.md) <- n04 -> [n05](../n05_multi_agent/README.md)

> **"Slow work gets a handle, old history gets a summary, and knowledge loads only when selected."**
>
> **Harness layer**: long-running capabilities.

---

## Goal

The core agent is runnable and recoverable, but long tasks introduce three pressures:

1. preloading all knowledge wastes context;
2. an ever-growing session eventually exceeds the model window;
3. a slow shell command blocks the agent loop.

Three ordinary plugins address them:

- a skill catalog plus `load_skill`;
- replayable history compaction;
- background `job_start/list/output/stop` tools.

![Three paths for long work](images/long-running.en.svg)

These capabilities appear only in [`profile-extended.json`](../../profile-extended.json). The default core profile does not load them.

---

## 1. Skills: Advertise the Catalog, Load the Body

Putting every skill body in the system prompt repeats irrelevant knowledge on every request and blurs optional knowledge with mandatory instructions.

`Skills.prompt()` advertises only:

```text
name + description
```

When a description matches the task, the model calls:

```text
load_skill(name)
```

Only then does the host read the `SKILL.md` body and return it as a tool result.

The example layout is:

```text
skills/
  verification/
    SKILL.md
```

The loader rediscovers the catalog before loading, so a removed or renamed manifest cannot silently return stale instructions.

---

## 2. Compaction: Replace the Surface, Preserve Facts

Compaction never deletes JSONL or mutates old events. It appends a new event:

```json
{
  "type": "history/summary",
  "data": {
    "content": "summary of old history",
    "through_seq": 42
  }
}
```

`Session.messages()` then projects:

```text
<conversation_summary>summary of old history</conversation_summary>
+ original messages after through_seq
```

The original events remain available for audit, UI, and rebuilding another projection.

### Critical invariant: never compact the active task

The loop appends `turn/start` before each user task. The compactor may summarize only completed history before the newest `turn/start`:

```text
completed old turns --------> summary
current turn/start ----------> preserved
current user/message --------> preserved verbatim
```

If the current task enters the summary, the model may see a retrospective description instead of the instruction it must execute. A real GPT-5.4 E2E failure exposed this bug and produced the regression test.

The same `through_seq` is compacted at most once, preventing repeated summaries of an unchanged prefix.

---

## 3. Background Jobs: Give Slow Work a Handle

`job_start(command)` returns `job-N` immediately while the process continues. The agent can keep reasoning and later use:

```text
job_start   start and return an ID
job_list    inspect all statuses
job_output  read current output
job_stop    terminate the process group
```

Output is written under `.nano/jobs/`, which Git ignores.

When the context closes, the Jobs plugin terminates running process groups and closes output streams. Background work still belongs to plugin lifecycle instead of leaking orphan processes.

---

## Why These Three Belong Together

Each handles something that should not block or fill the loop now:

| Pressure | Mechanism |
|---|---|
| Too much knowledge | advertise summaries, load bodies on demand |
| Too much history | append a summary and replace only model projection |
| Too much time | return a job ID and query later |

None requires a new special branch in `AgentLoop`.

---

## Code Map

| Location | Responsibility |
|---|---|
| [`extensions.py`](../../extensions.py) `Skills` | Discovery, catalog, and body loading |
| [`extensions.py`](../../extensions.py) `Compactor` | Pressure and old-history summarization |
| [`extensions.py`](../../extensions.py) `Jobs/Job` | Background process lifecycle |
| [`plugins.py`](../../plugins.py) `Session.messages` | Summary replacement projection |
| [`profile-extended.json`](../../profile-extended.json) | Explicit long-running composition |

---

## Run

Inspect the extended profile without a model request:

```bash
.venv/bin/python index.py \
  --profile profile-extended.json \
  --dump-plugins
```

Run real GPT-5.4 E2E scenarios:

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py extended compaction
```

`extended` requires this real tool path:

```text
load_skill -> job_start -> job_output
```

`compaction` seeds a completed long turn and verifies exactly one summary event, preservation of the active task, and cold-recovery equality.

---

## Experiments

1. Add a second skill and verify the prompt omits both bodies.
2. Delete an advertised skill before loading and observe a loud failure.
3. Lower the compaction threshold and inspect `through_seq`.
4. Invoke the compactor twice and verify one summary for the same prefix.
5. Start a long command, read partial output, then stop it.
6. Close the context while a job runs and verify process cleanup.

---

## Acceptance Criteria

After this lesson, you should be able to explain:

- why skill catalogs and bodies are separate;
- why a summary is a new fact, not mutation of old facts;
- why the current turn must remain outside old-history compaction;
- how job handles let the agent continue;
- why all three remain ordinary plugins.
