# n04：Agent 必须能长期工作 -- Skill、压缩与后台 Job

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · [n03](../n03_replayable_core/README.zh.md) ← n04 → [n05](../n05_multi_agent/README.zh.md)

> **“慢工作获得句柄，旧历史获得摘要，知识只在需要时加载。”**
>
> **Harness 层**：长期运行能力。

---

## 本课目标

核心 Agent 已经可运行、可恢复，但长期任务会遇到三个问题：

1. 所有知识预先进入 Prompt 会浪费上下文；
2. Session 持续增长，模型窗口终会装不下；
3. Shell 命令运行很久时，Agent 被同步阻塞。

本课通过三个普通插件解决它们：

- Skill catalog + `load_skill`；
- 可重放的 history compaction；
- `job_start/list/output/stop` 后台任务。

![长期任务的三条路径](images/long-running.zh.svg)

这些能力只出现在 [`profile-extended.json`](../../profile-extended.json)，默认核心 Profile 不加载它们。

---

## 1. Skill：先展示目录，再加载正文

把所有 Skill 正文放进 System Prompt 会造成两个问题：

- 每次请求重复发送大量不相关知识；
- 模型无法区分“可选择的知识”与“当前必须遵循的指令”。

`Skills.prompt()` 只展示：

```text
name + description
```

模型发现描述与任务匹配后，调用：

```text
load_skill(name)
```

Host 此时才读取 `SKILL.md` 正文并作为 Tool Result 返回。

示例目录：

```text
skills/
  verification/
    SKILL.md
```

Skill 文件在 YAML frontmatter 中声明名称与描述，正文保存完整操作方法。加载时重新扫描目录，避免使用已经删除或改名的陈旧正文。

---

## 2. Compaction：替换模型表面，不删除事实

压缩不是删除 JSONL，也不是修改旧事件。它追加一个新事件：

```json
{
  "type": "history/summary",
  "data": {
    "content": "旧历史摘要",
    "through_seq": 42
  }
}
```

之后 `Session.messages()` 投影为：

```text
<conversation_summary>旧历史摘要</conversation_summary>
+ through_seq 之后的原始消息
```

旧事件仍然存在，UI、审计和重新投影都能访问它们。

### 关键不变量：当前任务不能被压缩

Agent Loop 在每个 turn 开始时追加 `turn/start`。Compactor 只能摘要最新 `turn/start` **之前**的已完成历史：

```text
旧 turn ───────────────┐
                      ├─ summary
当前 turn/start ──────┘  不进入 summary
当前 user/message ─────── 保持原文
```

如果把当前用户任务一起压缩，模型可能只看到“对话摘要”，却看不到仍需执行的指令。真实 GPT-5.4 E2E 正是通过这一失败发现并修复了该边界。

同一 `through_seq` 只能生成一次摘要，避免每个模型步骤重复压缩相同前缀。

---

## 3. Background Job：慢工作获得 Handle

`job_start(command)` 立即返回 `job-N`，后台进程继续运行。Agent 可以继续推理，并通过其他工具管理它：

```text
job_start   启动并返回 ID
job_list    查看所有状态
job_output  读取当前输出
job_stop    终止进程组
```

输出写入工作区 `.nano/jobs/`，该目录不进入 Git。

Context 关闭时，Jobs 插件会终止仍在运行的进程组并关闭输出流。后台工作因此仍受插件生命周期管理，不是遗留在进程外的孤儿资源。

---

## 为什么三种能力属于同一课？

它们处理不同形式的“不能现在全部塞进 Loop”：

| 压力 | 解决方式 |
|---|---|
| 知识太多 | 目录先进入 Prompt，正文按需加载 |
| 历史太长 | 追加摘要，只替换模型可见投影 |
| 操作太慢 | 返回 Job ID，稍后查询或停止 |

三者都不需要修改 Agent Loop 的分支结构。它们通过 Prompt、Service 和 Tool 插件加入现有世界。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`extensions.py`](../../extensions.py) `Skills` | 发现、展示与加载 Skill |
| [`extensions.py`](../../extensions.py) `Compactor` | 压力判断与旧历史摘要 |
| [`extensions.py`](../../extensions.py) `Jobs/Job` | 后台进程与句柄生命周期 |
| [`plugins.py`](../../plugins.py) `Session.messages` | Summary replacement 投影 |
| [`profile-extended.json`](../../profile-extended.json) | 显式启用长期运行插件 |

---

## 运行

查看扩展组合，不调用模型：

```bash
.venv/bin/python index.py \
  --profile profile-extended.json \
  --dump-plugins
```

真实 GPT-5.4 E2E：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py extended compaction
```

`extended` 要求模型真实执行：

```text
load_skill -> job_start -> job_output
```

`compaction` 预置一个长旧 turn，验证恰好一个 summary event、当前任务保留，以及 JSONL 冷恢复等价。

---

## 建议实验

1. 添加第二个 Skill，确认 Prompt 只包含摘要而不包含正文。
2. 删除已展示的 Skill，再调用 `load_skill`，确认不会读取陈旧缓存。
3. 把压缩阈值调低，观察 `history/summary` 的 `through_seq`。
4. 连续调用 Compactor 两次，确认相同前缀只压缩一次。
5. 启动一个长命令，先读取部分输出，再调用 `job_stop`。
6. 在 Job 运行时关闭 Context，确认进程被回收。

---

## 验收标准

完成本课后，你应该能解释：

- 为什么 Skill catalog 与 Skill body 必须分开；
- 为什么摘要是新事实而不是对旧事实的修改；
- 为什么当前 turn 不能进入旧历史摘要；
- 为什么 Job ID 让 Agent 可以继续行动；
- 为什么这些能力仍然只是普通插件。
