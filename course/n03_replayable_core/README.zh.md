# n03：凡模型可见，皆可重建 -- 完成 1000 行核心

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · [n02](../n02_agent_spine/README.zh.md) ← n03 → [n04](../n04_long_running/README.zh.md)

> **“不要把 messages 当作事实；它只是事件流的一种投影。”**
>
> **Harness 层**：Prompt 组装、事件 Session、持久化与工具审计。

---

## 本课目标

本课把“能运行的 Agent”补成“可解释、可恢复的 Harness”：

- Prompt 由有序 contribution 组装；
- Session 是只追加事件流；
- 每次请求前记录精确 request header；
- 工具结果包含 `content` 与 `is_error`；
- Guard 决定也成为事件；
- JSONL 冷加载后重建相同 messages。

![从请求到冷恢复](images/replayable-request.zh.svg)

完成这一课后，核心代码仍受 1000 行预算约束，但已经是完整产品，不依赖扩展课程才能工作。

---

## 问题：为什么不能只保存 messages？

一个普通 chat history 只能回答“下一次准备发什么”，无法完整回答：

- 当时渲染出的 System Prompt 是什么？
- 模型看到了哪些 Tool schema？
- Tool Call 是否经过 Guard？
- 被拒绝和执行失败有什么区别？
- UI、恢复流程和模型输入是否来自同一事实来源？

因此 Session 保存领域事件，而不是某个 Provider 的可变消息数组。

---

## 1. Prompt 是 Contribution

`Prompt.register(name, text, order)` 让不同插件拥有自己的 Prompt section：

```text
0   base instructions
50  skill catalog
... future scoped context
```

`render()` 按 `(order, name)` 稳定排序。注册通过 effect 归属插件，卸载插件后 section 自动消失。

这比维护一个巨大字符串更重要的地方在于：身份、知识目录、运行时状态和策略提示可以独立进入与离开组合。

---

## 2. 事件是唯一事实来源

每个事件包含：

```json
{
  "seq": 7,
  "time": 1780000000.0,
  "type": "tool/result",
  "data": {"call_id": "call_1", "content": "...", "is_error": false}
}
```

核心不变量：

- `seq` 从零连续递增；
- 已接受事件不修改、不重排；
- `messages()` 每次从事件投影；
- JSONL 每行一个已接受事实；
- 冷加载拒绝不连续序列。

---

## 3. 请求前先记录 Header

Agent Loop 在调用模型**之前**追加 `request/header`：

```text
provider
model
rendered system prompt
exact tool schemas
```

如果网络调用失败，日志仍然能说明失败请求准备发送什么。若只在成功后记录，就无法重建失败边界。

这也自然帮助 Provider 的 Prompt Cache：稳定的 System Prompt、Tool schema 和 append-only messages 形成稳定前缀。但 Nano 不实现或保存模型 KV Cache。

---

## 4. Tool Result 必须结构化

工具执行返回：

```python
ToolResult(content="...", is_error=False)
```

以下情况都可以进入同一协议：

- 正常执行：`is_error=False`；
- Handler 抛错：捕获为 `is_error=True`；
- Policy 拒绝：不调用 Handler，返回错误结果；
- 模型下一步始终收到与 `call_id` 关联的 Tool Message。

Guard 同时追加：

```text
tool/guard_allowed
tool/guard_denied
```

因此日志能区分“工具失败”和“工具根本没有获准执行”。

---

## 5. 冷恢复必须得到相同投影

进程重启时，`Session(path)` 读取 JSONL 并验证序列。之后：

```python
restored.messages() == live_session.messages()
```

这个等式是本课最重要的测试。如果不成立，说明模型输入依赖了未持久化的隐藏状态。

Session 文件默认位于工作区的 `.nano/session.jsonl`。该目录被 Git 忽略，不应提交到仓库。

---

## 事件路径

一次有工具的 turn 会产生类似事件：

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

UI、调试、恢复和未来 projection 都消费同一条流，而不是各自维护一份状态。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`plugins.py`](../../plugins.py) `Session` | append、JSONL 与 messages 投影 |
| [`plugins.py`](../../plugins.py) `Prompt` | 有序、可撤销的 contribution |
| [`plugins.py`](../../plugins.py) `ToolResult/Tools` | 结构化执行结果 |
| [`plugins.py`](../../plugins.py) `AgentLoop` | 请求前 Header 与事件顺序 |
| [`plugins.py`](../../plugins.py) `permission_policy` | Guard 事实 |
| [`tests/test_runtime.py`](../../tests/test_runtime.py) | 冷恢复、Prompt、Guard 与行数预算 |

---

## 运行

本地验证：

```bash
.venv/bin/python -m pytest -q
```

真实 GPT-5.4 验证：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/smoke_azure.py
```

查看组合但不调用模型：

```bash
.venv/bin/python index.py --dump-plugins
```

---

## 建议实验

1. 写入两条事件后重启 Session，比较前后 messages。
2. 手工删除 JSONL 中间一行，确认冷加载拒绝序列缺口。
3. 挂载两个同 order 的 Prompt section，观察名称如何稳定打破平局。
4. 让 Tool handler 抛异常，确认模型得到错误 Tool Message，而 Loop 不崩溃。
5. 拒绝一个 Bash 调用，确认没有命令输出且日志出现 `tool/guard_denied`。
6. 修改核心源码超过 1000 行，观察行数预算测试失败。

---

## 验收标准

你应该能够从 JSONL 独立回答：

- 用户发了什么；
- 每次请求使用了哪个模型、Prompt 和工具集合；
- 模型选择了哪个 Tool Call；
- Guard 是否允许；
- Tool 成功、失败还是被拒绝；
- 重启后下一次请求会看到哪些 messages。

至此，1000 行核心完成。下一课开始的所有能力都只是普通扩展插件。
